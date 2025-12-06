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
        # Nota: não removemos do self.items para permitir merge posterior
        # Os items ficam como "tombstones" e visible_items() filtra-os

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
            # mesclar estado do item (contadores)
            self.items[iid].merge_state(ist)

    def visible_items(self):
        # Devolve lista agregada por nome: soma counters de instâncias com o mesmo nome.
        result = []
        names = set(self.set.value())
        
        for name in names:
            ids = self.set.instance_ids(name)
            total_target = 0
            total_acquired = 0
            
            for iid in ids:
                if iid in self.items:
                    total_target += self.items[iid].target.value()
                    total_acquired += self.items[iid].acquired.value()
            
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
        
        for iid in ids:
            if iid in self.items:
                total_target += self.items[iid].target.value()
                total_acquired += self.items[iid].acquired.value()
        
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

            # Apply quantities: represent server totals as a single replica contribution
            target_qty = 0
            acquired_qty = 0
            if isinstance(item_data, dict):
                target_qty = item_data.get("target_qty", 0)
                acquired_qty = item_data.get("acquired_qty", 0)

            if target_qty > 0:
                try:
                    server_replica = f"server_{replica_id}"
                    shopping_list.items[instance_id].target.merge_state({
                        'P': {server_replica: int(target_qty)},
                        'N': {}
                    })
                except Exception:
                    pass

            if acquired_qty > 0:
                try:
                    server_replica = f"server_{replica_id}"
                    shopping_list.items[instance_id].acquired.merge_state({
                        'P': {server_replica: int(acquired_qty)},
                        'N': {}
                    })
                except Exception:
                    pass
        
        return shopping_list

    def to_server_json(self):
        
        result = {
            "name": getattr(self, 'list_name', ""),
            "name_timestamp": getattr(self, 'name_timestamp', time.time()),
            "items": {}
        }
        
        # Agregar items por nome (usando visible_items)
        for item in self.visible_items():
            result["items"][item["name"]] = {
                "name": item["name"],
                "target_qty": item["target"],
                "acquired_qty": item["acquired"],
                "timestamp": time.time()  # timestamp atual
            }
        
        return result

