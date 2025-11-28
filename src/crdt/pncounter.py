class PNCounter:
    # Contador PN (Positive/Negative) em modo state-based.
    # Cada réplica mantém contagens P (incrementos) e N (decrementos) por replica_id.
    # Para mesclar estados usamos o máximo por réplica (G-counter behaviour).
    def __init__(self, replica_id):
        self.replica_id = replica_id
        # mapas replica_id -> valor acumulado
        self.P = {}  # positive increments
        self.N = {}  # negative increments

    def increment(self, x=1):
        # incrementa a componente P desta réplica (state change local)
        self.P[self.replica_id] = self.P.get(self.replica_id, 0) + int(x)

    def decrement(self, x=1):
        # incrementa a componente N desta réplica (state change local)
        self.N[self.replica_id] = self.N.get(self.replica_id, 0) + int(x)

    def get_state(self):
        # retorna o estado serializável do contador
        return {"P": dict(self.P), "N": dict(self.N)}

    def merge_state(self, state):
        # merge state-based: toma o máximo por replica_id (G-counter merge)
        if not isinstance(state, dict):
            return
        p = state.get("P", {}) or {}
        n = state.get("N", {}) or {}
        for replica, val in p.items():
            try:
                v = int(val)
            except Exception:
                v = 0
            self.P[replica] = max(self.P.get(replica, 0), v)
        for replica, val in n.items():
            try:
                v = int(val)
            except Exception:
                v = 0
            self.N[replica] = max(self.N.get(replica, 0), v)

    def value(self):
        # valor convergente: soma(P) - soma(N)
        return sum(self.P.values()) - sum(self.N.values())
