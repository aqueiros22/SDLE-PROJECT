import uuid
from pncounter import PNCounter

# ItemCRDT: representa um item da lista usando dois PNCounters
# - id: identificador único do item
# - name: nome do item (editável futuramente com LWW)
# - target: quantidade desejada (contador de incrementos)
# - acquired: quantidade adquirida (contador de incrementos)
class ItemCRDT:
    def __init__(self, item_id, name, replica_id):
        # identificador único do item
        self.id = item_id
        # nome do item
        self.name = name
        # contador para a quantidade alvo (PNCounter por réplica)
        self.target = PNCounter(replica_id)
        # contador para a quantidade adquirida
        self.acquired = PNCounter(replica_id)

    def is_done(self):
        # devolve True se a quantidade adquirida >= target
        return self.acquired.value() >= self.target.value()

    def set_target(self, delta):
        # aplica um delta (estrutura do PNCounter) ao target
        self.target.apply(delta)

    def set_acquired(self, delta):
        # aplica um delta ao acquired
        self.acquired.apply(delta)

    def to_dict(self):
        # representação simples para inspeção/serialização
        return {
            "id": self.id,
            "name": self.name,
            "target": self.target.value(),
            "acquired": self.acquired.value(),
            "done": self.is_done()  # apenas informação para UI
        }
