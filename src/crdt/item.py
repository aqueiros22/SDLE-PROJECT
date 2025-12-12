import uuid
from .pncounter import PNCounter
import time

# ItemCRDT: representa um item da lista usando dois PNCounters
# - name: nome do item
# - target: quantidade desejada (contador de incrementos)
# - acquired: quantidade adquirida (contador de incrementos)
class ItemCRDT:
    def __init__(self, name, replica_id):
       
        self.name = name
        # contador para a quantidade alvo (PNCounter por réplica)
        self.target = PNCounter(replica_id)
        # contador para a quantidade adquirida
        self.acquired = PNCounter(replica_id)
        # timestamp de criação do item (para distinguir itens com mesmo nome)
        self.created_at = time.time()
        # timestamp de remoção (None se não foi removido)
        self.removed_at = None
        # timestamp da última modificação
        self.last_modified = time.time()

    def is_done(self):
        # devolve True se a quantidade adquirida >= target
        return self.acquired.value() >= self.target.value()
    
    def is_removed(self):
        # devolve True se o item foi removido e não houve edições posteriores
        if self.removed_at is None:
            return False
        return self.removed_at > self.last_modified

    def mark_removed(self):
        # marca o item como removido
        self.removed_at = time.time()

    def increment_target(self, amount=1):
        # Incrementa o target pelo valor dado. 
        self.target.increment(amount)
        self.last_modified = time.time()

    def decrement_target(self, amount=1):
        # Decrementa o target pelo valor dado.
        self.target.decrement(amount)
        self.last_modified = time.time()

    def increment_acquired(self, amount=1):
        # Incrementa o acquired pelo valor dado.
        self.acquired.increment(amount)
        self.last_modified = time.time()

    def decrement_acquired(self, amount=1):
        # Decrementa o acquired pelo valor dado.
        self.acquired.decrement(amount)
        self.last_modified = time.time()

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
        self.last_modified = time.time()

    def set_acquired(self, delta):
        # compatibilidade: aceita um delta-state ou número
        if isinstance(delta, dict):
            self.acquired.merge_state(delta)
        else:
            try:
                self.acquired.increment(int(delta))
            except Exception:
                pass
        self.last_modified = time.time()

    def to_dict(self):
        # representação simples para inspeção/serialização
        return {
            "name": self.name,
            "target": self.target.value(),
            "acquired": self.acquired.value(),
            "target_qty": self.target.value(),
            "acquired_qty": self.acquired.value(),
            "done": self.is_done(),
            "created_at": self.created_at,
            "removed_at": self.removed_at,
            "last_modified": self.last_modified
        }

    def get_state(self):
        # devolve estado serializável do ItemCRDT
        return {
            "name": self.name,
            "target": self.target.get_state(),
            "acquired": self.acquired.get_state(),
            "target_qty": self.target.value(),
            "acquired_qty": self.acquired.value(),
            "created_at": self.created_at,
            "removed_at": self.removed_at,
            "last_modified": self.last_modified
        }

    def merge_state(self, state):
        # mescla estado de outro ItemCRDT (state-based)
        if not isinstance(state, dict):
            return
        # nome: manter como está (poderia usar LWW se necessário)
        # merge counters
        self.target.merge_state(state.get("target", {}))
        self.acquired.merge_state(state.get("acquired", {}))
        
        # merge timestamps - usar o mais recente para cada campo
        remote_created = state.get("created_at", 0)
        remote_removed = state.get("removed_at")
        remote_modified = state.get("last_modified", 0)
        
        # created_at: usar o mais antigo (primeiro a criar)
        if remote_created and remote_created < self.created_at:
            self.created_at = remote_created
        
        # removed_at: usar o mais recente se existir
        if remote_removed is not None:
            if self.removed_at is None or remote_removed > self.removed_at:
                self.removed_at = remote_removed
        
        # last_modified: usar o mais recente
        if remote_modified > self.last_modified:
            self.last_modified = remote_modified