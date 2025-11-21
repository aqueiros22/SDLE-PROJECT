class PNCounter:
    # Contador PN (Positive/Negative) para operações convergentes.
    # Cada réplica mantém contagens P (incrementos) e N (decrementos) por replica_id.
    def __init__(self, replica_id):
        self.replica_id = replica_id
        # mapas replica_id -> valor acumulado
        self.P = {}  # positive increments
        self.N = {}  # negative increments

    def increment(self, x=1):
        # incrementa a componente P desta réplica e devolve delta aplicável
        self.P[self.replica_id] = self.P.get(self.replica_id, 0) + x
        return {"P": {self.replica_id: x}}

    def decrement(self, x=1):
        # incrementa a componente N desta réplica e devolve delta aplicável
        self.N[self.replica_id] = self.N.get(self.replica_id, 0) + x
        return {"N": {self.replica_id: x}}

    def apply(self, delta):
        # aplica um delta recebido de outra réplica (soma por replica id)
        if "P" in delta:
            for replica, val in delta["P"].items():
                self.P[replica] = self.P.get(replica, 0) + val
        if "N" in delta:
            for replica, val in delta["N"].items():
                self.N[replica] = self.N.get(replica, 0) + val

    def value(self):
        # valor convergente: soma(P) - soma(N)
        return sum(self.P.values()) - sum(self.N.values())
