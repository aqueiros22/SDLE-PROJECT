import json
import threading
import time
import os
import sys
from typing import Callable, Optional, Dict, List, Tuple
import zmq

# ensure local directory is on path for direct script execution from parent
_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.append(_DIR)
from storage import LocalStorage
from consistent_hash import ConsistentHashRing, Node

DEFAULT_REQ_ADDR = "tcp://localhost:6000"
DEFAULT_PUB_ADDR = "tcp://localhost:6001"


def _parse_cluster_from_env() -> List[Node]:
    """Parse cluster nodes from env DYN_NODES.

    Formats supported (comma-separated list):
      - tcp://host:port  (PUB assumed port+1)
      - tcp://host:port|tcp://host:pubport
    """
    raw = os.environ.get("DYN_NODES", "").strip()
    nodes: List[Node] = []
    if not raw:
        return nodes
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    for i, p in enumerate(parts):
        if "|" in p:
            req, pub = p.split("|", 1)
        else:
            req = p
            # attempt to derive pub = port+1
            try:
                # naive parse for last colon
                host, port = req.rsplit(":", 1)
                pub = f"{host}:{int(port)+1}"
            except Exception:
                pub = DEFAULT_PUB_ADDR
        nid = f"n{i}:{req}"
        nodes.append(Node(id=nid, req_addr=req, pub_addr=pub))
    return nodes

class SyncClient:
    """Handles push (REQ) and near real-time updates (SUB) for shopping lists.

    Broadcast format from server PUB socket:
      topic: b"list_update"
      frames: [b"list_update", list_id_bytes, json_payload_bytes]
    """
    def __init__(self, storage: LocalStorage, req_addr: str = DEFAULT_REQ_ADDR, pub_addr: str = DEFAULT_PUB_ADDR):
        """Cluster-aware sync client.

        - If env DYN_NODES is set, it defines the cluster and this client acts as a coordinator
          (Dynamo-like) using consistent hashing and quorums with LWW conflict resolution.
        - Otherwise, falls back to single-node behavior using req_addr/pub_addr.
        Quorum params via env: DYN_N, DYN_R, DYN_W
        """
        self.storage = storage
        self._ctx = zmq.Context.instance()

        # cluster discovery
        nodes = _parse_cluster_from_env()
        if not nodes:
            # single-node fallback
            nodes = [Node(id="n0", req_addr=req_addr, pub_addr=pub_addr)]
        self._nodes: List[Node] = nodes
        self._ring = ConsistentHashRing(self._nodes, vnodes=int(os.environ.get("DYN_VNODES", "64") or 64))

        # quorum parameters
        total = len(self._nodes)
        self.N = max(1, min(int(os.environ.get("DYN_N", str(min(3, total)))), total))
        self.R = max(1, min(int(os.environ.get("DYN_R", str(max(1, (self.N // 2) + 1)))), self.N))
        self.W = max(1, min(int(os.environ.get("DYN_W", str(max(1, (self.N // 2) + 1)))), self.N))

        # request sockets per node
        self._req_socks: Dict[str, zmq.Socket] = {}
        for n in self._nodes:
            s = self._ctx.socket(zmq.REQ)
            s.setsockopt(zmq.RCVTIMEO, 2000)
            s.setsockopt(zmq.SNDTIMEO, 2000)
            s.setsockopt(zmq.LINGER, 0)
            s.connect(n.req_addr)
            self._req_socks[n.req_addr] = s

        # one SUB socket connected to all PUB endpoints
        self._sub = self._ctx.socket(zmq.SUB)
        for n in self._nodes:
            try:
                self._sub.connect(n.pub_addr)
            except Exception:
                # ignore bad endpoints; will still work with others
                pass
        self._sub.setsockopt_string(zmq.SUBSCRIBE, "list_update")

        self._callbacks: list[Callable[[], None]] = []
        self._stop = threading.Event()
        self._pending: set[str] = set()
        self._enabled = True
        self._locks: Dict[str, threading.Lock] = {n.req_addr: threading.Lock() for n in self._nodes}

        # hinted handoff: map target node addr -> {list_id -> payload}
        self._hints: Dict[str, Dict[str, dict]] = {}

        # threads
        self._thread = threading.Thread(target=self._listen_loop, name="SyncSubListener", daemon=True)
        self._retry_thread = threading.Thread(target=self._retry_loop, name="SyncRetryLoop", daemon=True)
        self._thread.start()
        self._retry_thread.start()

    def add_update_callback(self, cb: Callable[[], None]):
        self._callbacks.append(cb)

    def _emit_callbacks(self):
        for cb in list(self._callbacks):
            try:
                cb()
            except Exception:
                pass

    def close(self):
        self._stop.set()
        try:
            self._thread.join(timeout=1.5)
            self._retry_thread.join(timeout=1.5)
        except Exception:
            pass
        try:
            for s in list(self._req_socks.values()):
                try:
                    s.close(0)
                except Exception:
                    pass
            self._sub.close(0)
        finally:
            # don't term global ctx here; other components may use it
            pass

    def schedule_sync(self, list_id: str):
        if not list_id:
            return
        self._pending.add(list_id)

    def disable(self):
        """Simulate offline: queue changes but do not send/merge network updates."""
        self._enabled = False

    def enable(self):
        """Return to online mode and flush pending lists soon."""
        was_disabled = not self._enabled
        self._enabled = True
        if was_disabled:
            try:
                for lst in self.storage.all_lists():
                    self._pending.add(lst.id)
            except Exception:
                pass

    def _listen_loop(self):
        poller = zmq.Poller()
        poller.register(self._sub, zmq.POLLIN)
        while not self._stop.is_set():
            try:
                events = dict(poller.poll(timeout=250))
            except zmq.ContextTerminated:
                break
            except Exception:
                continue
            if self._sub in events:
                try:
                    frames = self._sub.recv_multipart(flags=zmq.NOBLOCK)
                except Exception:
                    continue
                if len(frames) < 3:
                    continue
                topic = frames[0].decode(errors="ignore")
                if topic != "list_update":
                    continue
                if not self._enabled:
                    # ignore incoming updates while offline simulation is on
                    continue
                list_id = frames[1].decode(errors="ignore")
                try:
                    payload = json.loads(frames[2].decode("utf-8"))
                except Exception:
                    continue
                if payload.get("id") != list_id:
                    continue
                # merge remote list
                self.storage.merge_remote_list(payload)
                self._emit_callbacks()

    def _pick_replicas(self, list_id: str) -> List[Node]:
        return self._ring.nodes_for_key(list_id, self.N)

    def _send_req(self, node: Node, msg: dict) -> Tuple[bool, Optional[dict]]:
        sock = self._req_socks.get(node.req_addr)
        if sock is None:
            return False, None
        lock = self._locks[node.req_addr]
        try:
            with lock:
                sock.send_json(msg)
                reply = sock.recv_json()
            return True, reply
        except zmq.error.Again:
            return False, {"ok": False, "error": "timeout"}
        except Exception as e:
            return False, {"ok": False, "error": str(e)}

    def _record_hint(self, node: Node, list_payload: dict):
        lid = list_payload.get("id")
        if not lid:
            return
        b = self._hints.setdefault(node.req_addr, {})
        b[lid] = list_payload

    def sync_list(self, list_id: str) -> Optional[dict]:
        local_list = self.storage.export_list(list_id)
        if not local_list:
            return None
        if not self._enabled:
            self.schedule_sync(list_id)
            return {"ok": False, "error": "disabled"}

        replicas = self._pick_replicas(list_id)
        msg = {"type": "sync", "client_id": self.storage.client_id, "list": local_list}

        successes = 0
        replies: List[dict] = []
        failed_nodes: List[Node] = []
        for node in replicas:
            ok, reply = self._send_req(node, msg)
            if ok and reply and reply.get("ok"):
                replies.append(reply)
                successes += 1
            else:
                failed_nodes.append(node)
                # store hinted handoff payload
                self._record_hint(node, local_list)
            if successes >= self.W:
                # we have quorum to consider write successful
                break

        if successes == 0 and replicas:
            # schedule for retry and report error
            self.schedule_sync(list_id)
            return {"ok": False, "error": "no replicas reachable"}

        # Merge authoritative version from replies using LWW (server already merged)
        best = None
        for r in replies:
            lst = r.get("list")
            if lst:
                if best is None:
                    best = lst
                else:
                    self.storage.merge_remote_list(lst)
                    best = self.storage.export_list(list_id)

        # Best-effort read-repair: if we have a merged best, push to failed replicas asynchronously
        if best:
            repair_msg = {"type": "sync", "client_id": self.storage.client_id, "list": best}
            for node in failed_nodes:
                ok, _ = self._send_req(node, repair_msg)
                if not ok:
                    self._record_hint(node, best)

            # remove from pending on success
            try:
                self._pending.discard(list_id)
            except Exception:
                pass

            self._emit_callbacks()
            return {"ok": True, "list": best}

        # If no best list assembled but have quorum W, return local success
        return {"ok": successes >= self.W, "error": None if successes >= self.W else "insufficient W"}

    def get_list(self, list_id: str) -> Optional[dict]:
        replicas = self._pick_replicas(list_id)
        replies: List[dict] = []
        for node in replicas:
            ok, reply = self._send_req(node, {"type": "get", "list_id": list_id})
            if ok and reply and reply.get("ok") and reply.get("list"):
                replies.append(reply.get("list"))
            if len(replies) >= self.R:
                break
        if not replies:
            return None
        # merge R replies using local LWW merge helper
        best = None
        for lst in replies:
            if best is None:
                best = lst
            else:
                self.storage.merge_remote_list(lst)
                best = self.storage.export_list(list_id)
        # best-effort read repair to all replicas with the best view
        if best:
            repair_msg = {"type": "sync", "client_id": self.storage.client_id, "list": best}
            for node in replicas:
                ok, _ = self._send_req(node, repair_msg)
                if not ok:
                    self._record_hint(node, best)
        return best

    def _retry_loop(self):
        # periodically retry syncing pending lists while not stopped
        backoff = 2.0
        while not self._stop.is_set():
            try:
                # deliver hinted handoff first
                if self._hints:
                    for addr, buckets in list(self._hints.items()):
                        node = next((n for n in self._nodes if n.req_addr == addr), None)
                        if node is None:
                            continue
                        # copy keys to avoid mutation during iteration
                        for lid in list(buckets.keys()):
                            payload = buckets.get(lid)
                            if not payload:
                                continue
                            ok, reply = self._send_req(node, {"type": "sync", "client_id": self.storage.client_id, "list": payload})
                            if ok and reply and reply.get("ok"):
                                try:
                                    del buckets[lid]
                                except Exception:
                                    pass
                        if not buckets:
                            try:
                                del self._hints[addr]
                            except Exception:
                                pass

                if not self._pending:
                    time.sleep(backoff)
                    continue
                # snapshot to avoid holding reference while syncing
                for list_id in list(self._pending):
                    if self._stop.is_set():
                        break
                    res = self.sync_list(list_id)
                    # small delay to avoid hammering
                    time.sleep(0.1)
            except Exception:
                # ignore and continue loop
                time.sleep(backoff)

# minimal manual test (run server first)
if __name__ == "__main__":
    st = LocalStorage()
    sync = SyncClient(st)
    lists = st.all_lists()
    if not lists:
        lst = st.create_list("Auto")
    else:
        lst = lists[0]
    print("Syncing list", lst.id)
    print(sync.sync_list(lst.id))
    time.sleep(1)
    sync.close()
