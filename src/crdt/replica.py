from .shoppinglist import ShoppingListCRDT

# Replica: wrapper simples que contém uma lista CRDT e métodos para enviar/receber deltas
class Replica:
    def __init__(self, replica_id):
        # id da réplica
        self.id = replica_id
        # instância da lista CRDT desta réplica
        self.list = ShoppingListCRDT(replica_id)

    def receive_state(self, state):
        # mescla estado recebido de outra réplica (state-based)
        self.list.merge_state(state)

    def send_state(self, other_replica):
        # envia o estado completo desta réplica para outra (chamada local neste exemplo)
        state = self.list.get_state()
        other_replica.receive_state(state)
