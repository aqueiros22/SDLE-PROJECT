import uuid
from .mapor import MapOR
from .item import ItemCRDT
import time


class ShoppingListCRDT:
    def __init__(self, replica_id):
        self.replica_id = replica_id
        # map-style observed-remove (name -> instance_ids)
        self.set = MapOR()
        # mapa instance_id -> ItemCRDT
        self.items = {}

    def add_item(self, name):
        # Adiciona um item à lista. Retorna o instance_id gerado.
        if not name:
            return None
        # gerar instance_id local
        instance_id = uuid.uuid4().hex
        self.set.add(name, instance_id)
        # criar ItemCRDT indexado por instance_id
        self.items[instance_id] = ItemCRDT(name, self.replica_id)
        return instance_id

    def remove_item(self, name):
        # Remove todas as instâncias de um item pelo nome.
        if not name:
            return
        self.set.remove(name)
        # Marcar os items como removidos com timestamp
        ids = self.set.adds.get(name, set())
        for iid in ids:
            if iid in self.items:
                self.items[iid].mark_removed()

    def increment_target(self, name, amount=1):
        # Incrementa o target de todas as instâncias visíveis de um item.
        ids = self.set.instance_ids(name)
        for iid in ids:
            if iid in self.items:
                self.items[iid].increment_target(amount)
                return  # incrementa apenas na primeira instância
        
    def decrement_target(self, name, amount=1):
        # Decrementa o target de todas as instâncias visíveis de um item.
        ids = self.set.instance_ids(name)
        for iid in ids:
            if iid in self.items:
                self.items[iid].decrement_target(amount)
                return

    def increment_acquired(self, name, amount=1):
        # Incrementa o acquired de todas as instâncias visíveis de um item.
        ids = self.set.instance_ids(name)
        for iid in ids:
            if iid in self.items:
                self.items[iid].increment_acquired(amount)
                return

    def decrement_acquired(self, name, amount=1):
        # Decrementa o acquired de todas as instâncias visíveis de um item.
        ids = self.set.instance_ids(name)
        for iid in ids:
            if iid in self.items:
                self.items[iid].decrement_acquired(amount)
                return

    def get_state(self):
        # Devolve o estado completo para sincronização.
        items_state = {iid: it.get_state() for iid, it in self.items.items()}
        return {"MapOR": self.set.get_state(), "items": items_state}

    def merge_state(self, state):
        # Mescla estado vindo de outra réplica (state-based).
        if not isinstance(state, dict):
            return
        mapor = state.get("MapOR", {}) or {}
        items = state.get("items", {}) or {}
        
        # mescla MapOR primeiro (para ter os instance_ids corretos)
        self.set.merge_state(mapor)
        
        # para cada item vindo, criar localmente se necessário e mesclar estado
        for iid, ist in items.items():
            if iid not in self.items:
                # criar ItemCRDT com o nome do estado recebido
                incoming_name = ist.get("name", "") if isinstance(ist, dict) else ""
                self.items[iid] = ItemCRDT(incoming_name, self.replica_id)
            # mesclar estado do item (contadores e timestamps)
            self.items[iid].merge_state(ist)

    def visible_items(self):
        # Devolve lista agregada por nome: soma counters de instâncias com o mesmo nome.
        # Exclui items que foram removidos e não tiveram edições posteriores.
        result = []
        names = set(self.set.value())
        
        for name in names:
            ids = self.set.instance_ids(name)
            total_target = 0
            total_acquired = 0
            any_visible = False
            
            for iid in ids:
                if iid in self.items:
                    item = self.items[iid]
                    # Verificar se o item não foi removido ou foi editado após remoção
                    if not item.is_removed():
                        total_target += item.target.value()
                        total_acquired += item.acquired.value()
                        any_visible = True
            
            if any_visible:
                result.append({
                    "name": name,
                    "target": total_target,
                    "acquired": total_acquired,
                    "done": total_acquired >= total_target,
                })
        
        return result

    def get_item(self, name):
        # Devolve o estado agregado de um item pelo nome.
        if name not in self.set.value():
            return None
        
        ids = self.set.instance_ids(name)
        total_target = 0
        total_acquired = 0
        any_visible = False
        
        for iid in ids:
            if iid in self.items:
                item = self.items[iid]
                if not item.is_removed():
                    total_target += item.target.value()
                    total_acquired += item.acquired.value()
                    any_visible = True
        
        if not any_visible:
            return None
        
        return {
            "name": name,
            "target": total_target,
            "acquired": total_acquired,
            "done": total_acquired >= total_target,
        }

    # ========== Funções de conversão JSON do servidor ==========

    @classmethod
    def from_server_json(cls, server_data, replica_id):

        shopping_list = cls(replica_id)
        
        # Guardar metadados da lista (nome e timestamp)
        shopping_list.list_name = server_data.get("name", "")
        shopping_list.name_timestamp = server_data.get("name_timestamp", 0)
        
        items = server_data.get("items", {})
        for map_key, item_data in items.items():
            if isinstance(item_data, dict) and item_data.get("name"):
                item_name = item_data.get("name")
                instance_id = str(map_key)
            else:
                item_name = str(map_key)
                instance_id = str(item_name)

            # Ensure the observed-remove map contains this instance
            shopping_list.set.add(item_name, instance_id)

            # Create ItemCRDT for this instance if necessary
            if instance_id not in shopping_list.items:
                shopping_list.items[instance_id] = ItemCRDT(item_name, shopping_list.replica_id)

            # Check if full CRDT state is available
            if isinstance(item_data, dict):
                target_state = item_data.get("target")
                acquired_state = item_data.get("acquired")
                
                if isinstance(target_state, dict) and ('P' in target_state or 'N' in target_state):
                    # Full CRDT state available - merge it
                    shopping_list.items[instance_id].target.merge_state(target_state)
                else:
                    # Legacy format - use target_qty as a single replica contribution
                    target_qty = item_data.get("target_qty", 0)
                    if target_qty > 0:
                        server_replica = f"server_{replica_id}"
                        shopping_list.items[instance_id].target.merge_state({
                            'P': {server_replica: int(target_qty)},
                            'N': {}
                        })
                
                if isinstance(acquired_state, dict) and ('P' in acquired_state or 'N' in acquired_state):
                    # Full CRDT state available - merge it
                    shopping_list.items[instance_id].acquired.merge_state(acquired_state)
                else:
                    # Legacy format - use acquired_qty as a single replica contribution
                    acquired_qty = item_data.get("acquired_qty", 0)
                    if acquired_qty > 0:
                        server_replica = f"server_{replica_id}"
                        shopping_list.items[instance_id].acquired.merge_state({
                            'P': {server_replica: int(acquired_qty)},
                            'N': {}
                        })
                
                # Merge timestamp fields
                if 'created_at' in item_data:
                    shopping_list.items[instance_id].created_at = item_data['created_at']
                if 'removed_at' in item_data:
                    shopping_list.items[instance_id].removed_at = item_data['removed_at']
                if 'last_modified' in item_data:
                    shopping_list.items[instance_id].last_modified = item_data['last_modified']
        
        return shopping_list

    def to_server_json(self):
        
        result = {
            "name": getattr(self, 'list_name', ""),
            "name_timestamp": getattr(self, 'name_timestamp', time.time()),
            "items": {}
        }
        
        # Include full CRDT state for proper merge (including removed items as tombstones)
        names = set(self.set.adds.keys())  # Usar adds em vez de value() para incluir tombstones
        for name in names:
            ids = self.set.adds.get(name, set())
            
            # Merge all PN-Counter states for this item name
            merged_target_p = {}
            merged_target_n = {}
            merged_acquired_p = {}
            merged_acquired_n = {}
            oldest_created = None
            latest_removed = None
            latest_modified = 0
            
            for iid in ids:
                if iid in self.items:
                    item = self.items[iid]
                    # Merge target P
                    for replica, val in item.target.P.items():
                        merged_target_p[replica] = max(merged_target_p.get(replica, 0), val)
                    # Merge target N
                    for replica, val in item.target.N.items():
                        merged_target_n[replica] = max(merged_target_n.get(replica, 0), val)
                    # Merge acquired P
                    for replica, val in item.acquired.P.items():
                        merged_acquired_p[replica] = max(merged_acquired_p.get(replica, 0), val)
                    # Merge acquired N
                    for replica, val in item.acquired.N.items():
                        merged_acquired_n[replica] = max(merged_acquired_n.get(replica, 0), val)
                    
                    # Merge timestamps
                    if oldest_created is None or item.created_at < oldest_created:
                        oldest_created = item.created_at
                    if item.removed_at is not None:
                        if latest_removed is None or item.removed_at > latest_removed:
                            latest_removed = item.removed_at
                    if item.last_modified > latest_modified:
                        latest_modified = item.last_modified
            
            # Compute values
            target_value = sum(merged_target_p.values()) - sum(merged_target_n.values())
            acquired_value = sum(merged_acquired_p.values()) - sum(merged_acquired_n.values())
            
            result["items"][name] = {
                "name": name,
                "target": {"P": merged_target_p, "N": merged_target_n},
                "acquired": {"P": merged_acquired_p, "N": merged_acquired_n},
                "target_qty": target_value,
                "acquired_qty": acquired_value,
                "created_at": oldest_created or time.time(),
                "removed_at": latest_removed,  # None se não foi removido
                "last_modified": latest_modified,
                "timestamp": time.time()
            }
        
        return result