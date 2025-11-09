from __future__ import annotations

import hashlib
from dataclasses import dataclass
from bisect import bisect_right
from typing import List, Tuple, Iterable


@dataclass(frozen=True)
class Node:
    """Represents a storage node with REQ and PUB addresses.

    id: stable identifier, typically derived from addresses
    req_addr: ZeroMQ REQ endpoint (server REP binds here)
    pub_addr: ZeroMQ PUB endpoint (server PUB binds here)
    """
    id: str
    req_addr: str
    pub_addr: str


class ConsistentHashRing:
    """Simple consistent hashing ring with virtual nodes.

    - Deterministically maps a key to an ordered list of nodes (primary + successors).
    - Uses md5 hashing (sufficient for stable distribution here).
    """

    def __init__(self, nodes: Iterable[Node] | None = None, vnodes: int = 64):
        self.vnodes = max(1, int(vnodes))
        # ring holds tuples of (hash_int, node_index)
        self._ring: List[Tuple[int, int]] = []
        self._nodes: List[Node] = []
        if nodes:
            for n in nodes:
                self.add_node(n)

    @staticmethod
    def _h(data: str) -> int:
        return int(hashlib.md5(data.encode("utf-8")).hexdigest(), 16)

    def add_node(self, node: Node):
        idx = len(self._nodes)
        self._nodes.append(node)
        # add virtual nodes
        for v in range(self.vnodes):
            h = self._h(f"{node.id}::{v}")
            self._ring.append((h, idx))
        # keep ring sorted
        self._ring.sort(key=lambda t: t[0])

    def nodes_for_key(self, key: str, n: int) -> List[Node]:
        """Return up to n distinct nodes for the given key (clockwise on ring)."""
        if not self._nodes:
            return []
        n = max(1, min(int(n), len(self._nodes)))
        kh = self._h(key)
        # find first vnode >= key hash
        i = bisect_right(self._ring, (kh, len(self._nodes)))
        seen = set()
        out: List[Node] = []
        # walk ring collecting unique node indices
        j = i
        total = len(self._ring)
        while len(out) < n and total > 0:
            if j >= total:
                j = 0
            _, node_idx = self._ring[j]
            if node_idx not in seen:
                seen.add(node_idx)
                out.append(self._nodes[node_idx])
            j += 1
            if j == i and len(out) >= n:
                break
        return out

    @property
    def nodes(self) -> List[Node]:
        return list(self._nodes)
