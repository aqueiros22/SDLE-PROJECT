import uuid
from orset import ORSet
from item import ItemCRDT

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
        
        delta = self.set.add(item_id)
        if item_id not in self.items:
            self.items[item_id] = ItemCRDT(item_id, name, self.replica_id)
        return delta

    def remove_item(self, item_id):
        # remove (tombstone) o ID no ORSet; aplica remoção por tags
        delta = self.set.remove(item_id)
        return delta

    def apply_delta(self, delta):
        # aplica um delta recebido de outra réplica ao ORSet
        # (não propaga mudanças de fields dos ItemCRDT neste exemplo simples)
        self.set.apply(delta)

