import json
import os
import signal
import sys
import time
from typing import Any, Dict, Tuple

import zmq

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server_state.json")
BIND_ADDR = os.environ.get("LWW_SERVER_ADDR", "tcp://*:6000")
PUB_ADDR = os.environ.get("LWW_SERVER_PUB_ADDR", "tcp://*:6001")


# ---------- persistence ----------

def load_state() -> Dict[str, Any]:
    if not os.path.exists(STATE_FILE):
        return {"lists": {}}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"lists": {}}


def save_state(state: Dict[str, Any]) -> None:
    tmp = STATE_FILE + ".tmp"
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_FILE)


# ---------- utils ----------

def _ts(v: Any) -> int:
    try:
        return int(v)
    except Exception:
        return 0


def _origin(v: Any) -> str:
    return str(v) if v is not None else ""


def _lww_pick(a: Dict[str, Any] | None, b: Dict[str, Any] | None) -> Dict[str, Any] | None:
    """Pick winner by last_modified; tie-break by origin lexicographically."""
    if a is None and b is None:
        return None
    if a is None:
        return b
    if b is None:
        return a
    ta, tb = _ts(a.get("last_modified")), _ts(b.get("last_modified"))
    if ta > tb:
        return a
    if tb > ta:
        return b
    # tie-breaker: origin string
    oa, ob = _origin(a.get("origin")), _origin(b.get("origin"))
    if oa >= ob:
        return a
    return b


def _ensure_item_map(lst: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    # Normalize items to a dict map by id for easier merging
    items = lst.get("items")
    if not items:
        return {}
    if isinstance(items, dict):
        return {k: dict(v) for k, v in items.items()}
    # list -> dict
    m: Dict[str, Dict[str, Any]] = {}
    for it in items:
        iid = it.get("id")
        if iid:
            m[iid] = dict(it)
    return m


def _items_to_list(m: Dict[str, Dict[str, Any]]):
    # Convert back to list, sorted by name then id for deterministic output
    arr = list(m.values())
    arr.sort(key=lambda x: (str(x.get("name", "")).lower(), str(x.get("id", ""))))
    return arr


# ---------- merge logic (LWW) ----------

def lww_merge_lists(server: Dict[str, Any] | None, client: Dict[str, Any]) -> Dict[str, Any]:
    """Merge client list into server using Last-Writer-Wins with local clocks.

    Fields expected on list and items:
      - last_modified: int (epoch ns or ms, client-provided)
      - origin: client_id (string) to break ties
      - deleted: optional bool for tombstones
    """
    if server is None:
        # Normalize client shape and return
        out = dict(client)
        out.setdefault("deleted", False)
        cim = _ensure_item_map(out)
        out["items"] = _items_to_list(cim)
        return out

    s = dict(server)
    c = dict(client)
    s.setdefault("deleted", False)
    c.setdefault("deleted", False)

    # Pick list-level metadata by LWW
    winner = _lww_pick(s, c)
    out: Dict[str, Any] = {**s, **c, **winner}  # winner fields override

    # Merge items by id using LWW, honoring tombstones
    sm = _ensure_item_map(s)
    cm = _ensure_item_map(c)
    all_ids = set(sm.keys()) | set(cm.keys())
    merged: Dict[str, Dict[str, Any]] = {}
    for iid in all_ids:
        merged[iid] = dict(_lww_pick(sm.get(iid), cm.get(iid)) or {})
    # Drop items that are tombstoned (deleted=True)
    merged = {iid: it for iid, it in merged.items() if not bool(it.get("deleted", False))}

    out["items"] = _items_to_list(merged)
    return out


# ---------- server ----------

def handle_message(state: Dict[str, Any], msg: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return (new_state, reply)."""
    mtype = msg.get("type")
    if mtype == "ping":
        return state, {"ok": True, "ts": time.time_ns()}

    if mtype == "get":
        list_id = msg.get("list_id")
        if not list_id:
            return state, {"ok": False, "error": "missing list_id"}
        lst = state.get("lists", {}).get(list_id)
        return state, {"ok": True, "list": lst}

    if mtype == "sync":
        client_id = str(msg.get("client_id") or "")
        incoming = msg.get("list")
        if not isinstance(incoming, dict):
            return state, {"ok": False, "error": "missing list"}
        list_id = incoming.get("id")
        if not list_id:
            return state, {"ok": False, "error": "missing list.id"}

        # ensure origin is set at list level if missing (helps tie-break)
        incoming = dict(incoming)
        incoming.setdefault("origin", client_id)
        # Merge
        curr = state.get("lists", {}).get(list_id)
        merged = lww_merge_lists(curr, incoming)
        # Persist
        state.setdefault("lists", {})[list_id] = merged
        save_state(state)
    return state, {"ok": True, "list": merged}

    return state, {"ok": False, "error": f"unknown type: {mtype}"}


def main() -> None:
    ctx = zmq.Context.instance()
    rep_sock = ctx.socket(zmq.REP)
    rep_sock.bind(BIND_ADDR)
    pub_sock = ctx.socket(zmq.PUB)
    pub_sock.bind(PUB_ADDR)
    print(f"LWW server listening on {BIND_ADDR}; PUB on {PUB_ADDR}; state file: {STATE_FILE}")

    state = load_state()

    def broadcast_list(list_obj: Dict[str, Any]):
        try:
            # topic, list_id, json_payload
            pub_sock.send_multipart([
                b"list_update",
                str(list_obj.get("id", "")).encode("utf-8"),
                json.dumps(list_obj).encode("utf-8"),
            ])
        except Exception as e:
            print(f"Broadcast error: {e}")

    def _shutdown(_sig=None, _frm=None):
        try:
            rep_sock.close(0)
            pub_sock.close(0)
        finally:
            ctx.term()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while True:
        try:
            msg = rep_sock.recv_json()
        except KeyboardInterrupt:
            break
        except Exception as e:
            rep_sock.send_json({"ok": False, "error": f"bad json: {e}"})
            continue
        try:
            state, reply = handle_message(state, msg)
            # If sync succeeded, broadcast
            if reply.get("ok") and reply.get("list") and msg.get("type") == "sync":
                broadcast_list(reply.get("list"))
        except Exception as e:
            reply = {"ok": False, "error": f"server error: {e}"}
        rep_sock.send_json(reply)

    _shutdown()


if __name__ == "__main__":
    main()
