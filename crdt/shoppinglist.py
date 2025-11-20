from orset import ORSet
from item import ItemCRDT

# ShoppingListCRDT: lista de compras como CRDT composta
# - usa um OR-Set para gerir nomes dos itens (adicionar/remover)
# - mantém um dicionário de ItemCRDT para quantidades/estado por item
class ShoppingListCRDT:
    def __init__(self, replica_id):
        # id da réplica proprietária desta instância
        self.replica_id = replica_id
        # conjunto observado para os nomes dos itens
        self.set = ORSet()
        # mapa name -> ItemCRDT
        self.items = {}  # name -> ItemCRDT

    def add_item(self, name):
        # adiciona o nome ao ORSet e cria o ItemCRDT localmente se necessário
        delta = self.set.add(name)
        if name not in self.items:
            self.items[name] = ItemCRDT(name, self.replica_id)
        return delta

    def remove_item(self, name):
        # remove (tombstone) o nome no ORSet; aplica remoção por tags
        delta = self.set.remove(name)
        return delta

    def apply_delta(self, delta):
        # aplica um delta recebido de outra réplica ao ORSet
        # (não propaga mudanças de fields dos ItemCRDT neste exemplo simples)
        self.set.apply(delta)

