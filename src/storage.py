from __future__ import annotations
import json
import os
import uuid
import time
from dataclasses import dataclass, asdict, field
from typing import Dict, List, Optional

DATA_FILE_NAME = "shopping_data.json"
CLIENT_ID_FILE = "client_id.txt"


def now_ts() -> int:
    return time.time_ns()


@dataclass
class Item:
    id: str
    name: str
    target_qty: int = 1
    acquired_qty: int = 0
    acquired: bool = False
    last_modified: int = field(default_factory=now_ts)
    origin: str = ""
    deleted: bool = False


@dataclass
class ShoppingList:
    id: str
    name: str
    items: List[Item] = field(default_factory=list)
    last_modified: int = field(default_factory=now_ts)
    origin: str = ""


class LocalStorage:
    """Simple JSON-file storage for shopping lists.

    Structure:
    {
        "lists": {
            "<list_id>": {
                "id": "...",
                "name": "...",
                "items": [{...}]
            },
            ...
        },
        "selected_list_id": "<list_id>" | null
    }
    """

    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
        self.base_dir = base_dir
        self.data_path = os.path.join(self.base_dir, DATA_FILE_NAME)
        self.client_id_path = os.path.join(self.base_dir, CLIENT_ID_FILE)
        self.client_id = self._load_or_create_client_id()
        self._data = {"lists": {}, "selected_list_id": None}
        self._load()

    # ------------ public API ------------
    def all_lists(self) -> List[ShoppingList]:
        out = []
        for ld in self._data["lists"].values():
            if bool(ld.get("deleted", False)):
                continue
            out.append(self._dict_to_list(ld))
        return out

    def get_list(self, list_id: str) -> Optional[ShoppingList]:
        ld = self._data["lists"].get(list_id)
        if not ld or bool(ld.get("deleted", False)):
            return None
        return self._dict_to_list(ld)

    def create_list(self, name: str) -> ShoppingList:
        list_id = uuid.uuid4().hex
        new_list = ShoppingList(id=list_id, name=name, origin=self.client_id)
        self._touch_list_meta(new_list)
        self._data["lists"][list_id] = self._list_to_dict(new_list)
        self._data["selected_list_id"] = list_id
        self._save()
        return new_list

    def rename_list(self, list_id: str, new_name: str) -> None:
        lst = self._data["lists"].get(list_id)
        if not lst:
            return
        lst["name"] = new_name
        # bump list metadata
        lst["last_modified"] = now_ts()
        lst["origin"] = self.client_id
        self._save()

    def delete_list(self, list_id: str) -> None:
        if list_id in self._data["lists"]:
            del self._data["lists"][list_id]
            if self._data.get("selected_list_id") == list_id:
                self._data["selected_list_id"] = None
            self._save()

    def tombstone_list(self, list_id: str) -> None:
        lst = self._data["lists"].get(list_id)
        if not lst:
            return
        lst["deleted"] = True
        lst["last_modified"] = now_ts()
        lst["origin"] = self.client_id
        # if selected, unselect
        if self._data.get("selected_list_id") == list_id:
            self._data["selected_list_id"] = None
        self._save()

    def set_selected_list(self, list_id: Optional[str]) -> None:
        self._data["selected_list_id"] = list_id
        self._save()

    def get_selected_list_id(self) -> Optional[str]:
        return self._data.get("selected_list_id")

    # item operations
    def add_item(self, list_id: str, name: str, target_qty: int = 1) -> Item:
        it = Item(id=uuid.uuid4().hex, name=name, target_qty=max(1, int(target_qty)), origin=self.client_id)
        lst = self._data["lists"].get(list_id)
        if not lst:
            raise ValueError("List not found")
        lst.setdefault("items", []).append(asdict(it))
        # bump list metadata
        lst["last_modified"] = now_ts()
        lst["origin"] = self.client_id
        self._save()
        return it

    def delete_item(self, list_id: str, item_id: str) -> None:
        lst = self._data["lists"].get(list_id)
        if not lst:
            return
        # mark tombstone instead of removing, so deletion wins in LWW sync
        new_items = []
        found = False
        for i in lst.get("items", []) or []:
            if i.get("id") == item_id:
                found = True
                i = dict(i)
                i["deleted"] = True
                i["last_modified"] = now_ts()
                i["origin"] = self.client_id
            new_items.append(i)
        lst["items"] = new_items
        if found:
            lst["last_modified"] = now_ts()
            lst["origin"] = self.client_id
        self._save()

    def toggle_acquired(self, list_id: str, item_id: str) -> None:
        item = self._find_item_dict(list_id, item_id)
        if item is None:
            return
        item["acquired"] = not bool(item.get("acquired", False))
        item["last_modified"] = now_ts()
        item["origin"] = self.client_id
        lst = self._data["lists"].get(list_id)
        if lst:
            lst["last_modified"] = now_ts()
            lst["origin"] = self.client_id
        self._save()

    def set_quantities(self, list_id: str, item_id: str, *, target_qty: Optional[int] = None, acquired_qty: Optional[int] = None) -> None:
        item = self._find_item_dict(list_id, item_id)
        if item is None:
            return
        if target_qty is not None:
            item["target_qty"] = max(1, int(target_qty))
        if acquired_qty is not None:
            item["acquired_qty"] = max(0, int(acquired_qty))
        # auto-toggle acquired if acquired_qty meets/exceeds target_qty; un-toggle if below
        try:
            tq = int(item.get("target_qty", 1))
            aq = int(item.get("acquired_qty", 0))
            item["acquired"] = aq >= tq
        except Exception:
            # if values are unexpected, do not change acquired flag
            pass
        # bump item and list metadata
        item["last_modified"] = now_ts()
        item["origin"] = self.client_id
        lst = self._data["lists"].get(list_id)
        if lst:
            lst["last_modified"] = now_ts()
            lst["origin"] = self.client_id
        self._save()

    # ------------ internals ------------
    def _find_item_dict(self, list_id: str, item_id: str) -> Optional[Dict]:
        lst = self._data["lists"].get(list_id)
        if not lst:
            return None
        for item in lst.get("items", []):
            if item.get("id") == item_id:
                return item
        return None

    def _list_to_dict(self, lst: ShoppingList) -> Dict:
        # ensure each item has metadata
        items = []
        for i in lst.items:
            d = asdict(i)
            d.setdefault("last_modified", now_ts())
            d.setdefault("origin", self.client_id or "")
            d.setdefault("deleted", False)
            items.append(d)
        out = {
            "id": lst.id,
            "name": lst.name,
            "items": items,
            "last_modified": getattr(lst, "last_modified", now_ts()),
            "origin": getattr(lst, "origin", self.client_id or ""),
        }
        return out

    def _dict_to_list(self, d: Dict) -> ShoppingList:
        if not d:
            raise ValueError("Invalid list dict")
        # backfill defaults
        norm_items = []
        for it in d.get("items", []):
            it = dict(it)
            it.setdefault("acquired", bool(it.get("acquired", False)))
            it.setdefault("acquired_qty", int(it.get("acquired_qty", 0)))
            it.setdefault("target_qty", max(1, int(it.get("target_qty", 1))))
            it.setdefault("last_modified", now_ts())
            it.setdefault("origin", d.get("origin", ""))
            it.setdefault("deleted", False)
            norm_items.append(Item(**it))
        return ShoppingList(
            id=d["id"],
            name=d.get("name", ""),
            items=norm_items,
            last_modified=int(d.get("last_modified", now_ts())),
            origin=str(d.get("origin", "")),
        )

    def _load(self) -> None:
        if not os.path.exists(self.data_path):
            self._save()  # create empty file
            return
        try:
            with open(self.data_path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except Exception:
            # fallback to empty
            self._data = {"lists": {}, "selected_list_id": None}
        # ensure lists have required fields
        for lst in self._data.get("lists", {}).values():
            lst.setdefault("last_modified", now_ts())
            lst.setdefault("origin", self.client_id)
            lst.setdefault("deleted", False)
            fixed_items = []
            for it in lst.get("items", []) or []:
                it = dict(it)
                it.setdefault("last_modified", now_ts())
                it.setdefault("origin", lst.get("origin", self.client_id))
                fixed_items.append(it)
            lst["items"] = fixed_items

    def _save(self) -> None:
        os.makedirs(self.base_dir, exist_ok=True)
        with open(self.data_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)

    # ------------ sync helpers ------------
    def _load_or_create_client_id(self) -> str:
        try:
            if os.path.exists(self.client_id_path):
                with open(self.client_id_path, "r", encoding="utf-8") as f:
                    cid = f.read().strip()
                    if cid:
                        return cid
            cid = uuid.uuid4().hex[:8]
            with open(self.client_id_path, "w", encoding="utf-8") as f:
                f.write(cid)
            return cid
        except Exception:
            return uuid.uuid4().hex[:8]

    def _touch_list_meta(self, lst: ShoppingList | Dict):
        if isinstance(lst, ShoppingList):
            lst.last_modified = now_ts()
            lst.origin = self.client_id
        elif isinstance(lst, dict):
            lst["last_modified"] = now_ts()
            lst["origin"] = self.client_id

    def export_list(self, list_id: str) -> Optional[Dict]:
        lst = self._data["lists"].get(list_id)
        if not lst:
            return None
        # ensure integrity
        out = dict(lst)
        out.setdefault("last_modified", now_ts())
        out.setdefault("origin", self.client_id)
        items = []
        for it in out.get("items", []) or []:
            it = dict(it)
            it.setdefault("last_modified", now_ts())
            it.setdefault("origin", out.get("origin", self.client_id))
            items.append(it)
        out["items"] = items
        return out

    # LWW merge similar to server
    @staticmethod
    def _ts(v) -> int:
        try:
            return int(v)
        except Exception:
            return 0

    @staticmethod
    def _origin(v) -> str:
        return str(v) if v is not None else ""

    @classmethod
    def _lww_pick(cls, a: Optional[Dict], b: Optional[Dict]) -> Optional[Dict]:
        if a is None and b is None:
            return None
        if a is None:
            return b
        if b is None:
            return a
        ta, tb = cls._ts(a.get("last_modified")), cls._ts(b.get("last_modified"))
        if ta > tb:
            return a
        if tb > ta:
            return b
        oa, ob = cls._origin(a.get("origin")), cls._origin(b.get("origin"))
        return a if oa >= ob else b

    @staticmethod
    def _ensure_item_map(lst: Dict[str, any]) -> Dict[str, Dict]:
        items = lst.get("items")
        if not items:
            return {}
        if isinstance(items, dict):
            return {k: dict(v) for k, v in items.items()}
        m: Dict[str, Dict] = {}
        for it in items:
            iid = it.get("id")
            if iid:
                m[iid] = dict(it)
        return m

    @staticmethod
    def _items_to_list(m: Dict[str, Dict]):
        arr = list(m.values())
        arr.sort(key=lambda x: (str(x.get("name", "")).lower(), str(x.get("id", ""))))
        return arr

    def merge_remote_list(self, incoming: Dict) -> Dict:
        if not isinstance(incoming, dict) or not incoming.get("id"):
            return incoming
        list_id = incoming["id"]
        current = self._data["lists"].get(list_id)
        if current is None:
            # accept incoming as is after normalization
            self._data["lists"][list_id] = self._normalize_list_dict(incoming)
            self._save()
            return self._data["lists"][list_id]

        s = self._normalize_list_dict(current)
        c = self._normalize_list_dict(incoming)
        winner = self._lww_pick(s, c)
        out = {**s, **c, **winner}
        sm = self._ensure_item_map(s)
        cm = self._ensure_item_map(c)
        all_ids = set(sm) | set(cm)
        merged: Dict[str, Dict] = {}
        for iid in all_ids:
            merged[iid] = dict(self._lww_pick(sm.get(iid), cm.get(iid)) or {})
        merged = {iid: it for iid, it in merged.items() if not bool(it.get("deleted", False))}
        out["items"] = self._items_to_list(merged)
        self._data["lists"][list_id] = out
        self._save()
        return out

    def _normalize_list_dict(self, d: Dict) -> Dict:
        d = dict(d)
        d.setdefault("last_modified", now_ts())
        d.setdefault("origin", self.client_id)
        items = []
        for it in d.get("items", []) or []:
            it = dict(it)
            it.setdefault("last_modified", now_ts())
            it.setdefault("origin", d.get("origin", self.client_id))
            items.append(it)
        d["items"] = items
        return d
