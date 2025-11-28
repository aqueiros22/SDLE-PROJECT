import uuid
from .pncounter import PNCounter

# ItemCRDT: representa um item da lista usando dois PNCounters
# - id: identificador único do item
# - name: nome do item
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
        # compatibilidade: aceita um delta-state ou número
        # se for dicionário, assume state e faz merge; se for número, aplica incremento
        if isinstance(delta, dict):
            self.target.merge_state(delta)
        else:
            try:
                self.target.increment(int(delta))
            except Exception:
                pass

    def set_acquired(self, delta):
        # compatibilidade: aceita um delta-state ou número
        if isinstance(delta, dict):
            self.acquired.merge_state(delta)
        else:
            try:
                self.acquired.increment(int(delta))
            except Exception:
                pass

    def to_dict(self):
        # representação simples para inspeção/serialização
        return {
            "id": self.id,
            "name": self.name,
            "target": self.target.value(),
            "acquired": self.acquired.value(),
            "target_qty": self.target.value(),
            "acquired_qty": self.acquired.value(),
            "done": self.is_done()  # apenas informação para UI
        }

    def get_state(self):
        # devolve estado serializável do ItemCRDT
        return {
            "id": self.id,
            "name": self.name,
            "target": self.target.get_state(),
            "acquired": self.acquired.get_state(),
            "target_qty": self.target.value(),
            "acquired_qty": self.acquired.value(),
        }

    def merge_state(self, state):
        # mescla estado de outro ItemCRDT (state-based)
        if not isinstance(state, dict):
            return
        # nome: manter como está (poderia usar LWW se necessário)
        # merge counters
        self.target.merge_state(state.get("target", {}))
        self.acquired.merge_state(state.get("acquired", {}))
