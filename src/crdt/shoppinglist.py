import uuid
from .orset import ORSet
from .item import ItemCRDT

# ShoppingListCRDT: lista de compras como CRDT composta
# - usa um OR-Set para gerir IDs dos itens (adicionar/remover)
# - mantém um dicionário de ItemCRDT para quantidades/estado por item
class ShoppingListCRDT:
    def __init__(self, replica_id):
        # id da réplica proprietária desta instância
        self.replica_id = replica_id
        # conjunto observado para os IDs dos itens
        self.set = ORSet()
        # mapa item_id -> ItemCRDT
        self.items = {}  # item_id -> ItemCRDT

    def add_item(self, name, item_id=None):
        # gera ID único se não fornecido, adiciona o ID ao ORSet e cria o ItemCRDT
        if not item_id:
            item_id = str(uuid.uuid4())
        # operação local: atualiza ORSet e cria item localmente
        self.set.add(item_id)
        if item_id not in self.items:
            self.items[item_id] = ItemCRDT(item_id, name, self.replica_id)
        return item_id

    def remove_item(self, item_id):
        # operação local: marca item_id como removido no ORSet
        self.set.remove(item_id)

    def get_state(self):
        # devolve todo o estado da lista (orset + estados dos items)
        items_state = {iid: it.get_state() for iid, it in self.items.items()}
        return {"orset": self.set.get_state(), "items": items_state}

    def merge_state(self, state):
        # mescla estado vindo de outra réplica (state-based)
        if not isinstance(state, dict):
            return
        orst = state.get("orset", {}) or {}
        items = state.get("items", {}) or {}
        # mescla OR-Set
        self.set.merge_state(orst)
        # para cada item vindo, criar localmente se necessário e mesclar estado
        for iid, ist in items.items():
            if iid not in self.items:
                # criar item local com nome vindo (se presente)
                name = ist.get("name") if isinstance(ist, dict) else None
                self.items[iid] = ItemCRDT(iid, name or "", self.replica_id)
            # mesclar estado do item (contadores, etc.)
            self.items[iid].merge_state(ist)

    def visible_items(self):
        # devolve lista de ItemCRDT cujo id está presente no OR-Set
        ids = set(self.set.value())
        return [self.items[iid] for iid in ids if iid in self.items]
    

