from shoppinglist import ShoppingListCRDT

# Replica: wrapper simples que contém uma lista CRDT e métodos para enviar/receber deltas
class Replica:
    def __init__(self, replica_id):
        # id da réplica
        self.id = replica_id
        # instância da lista CRDT desta réplica
        self.list = ShoppingListCRDT(replica_id)

    def receive(self, delta):
        # aplica um delta recebido de outra réplica
        self.list.apply_delta(delta)

    def send(self, delta, other_replica):
        # envia delta para outra réplica (chamada local neste exemplo)
        other_replica.receive(delta)
