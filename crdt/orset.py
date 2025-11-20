import uuid

# OR-Set (Observed-Remove Set) simples
# Mantém tags únicas por adição e um conjunto de remoções por elemento.
class ORSet:
    def __init__(self):
        # mapa element -> conjunto de tags que representam adições
        self.adds = {}     # element -> set of unique tags
        # mapa element -> conjunto de tags removidas
        self.removes = {}  # element -> set of tags removed

    def add(self, element):
        # gera uma tag única para esta adição e retorna delta aplicável
        tag = uuid.uuid4().hex
        self.adds.setdefault(element, set()).add(tag)
        return {"add": [(element, tag)]}

    def remove(self, element):
        # marca todas as tags conhecidas do elemento como removidas (tombstone)
        tags = self.adds.get(element, set())
        self.removes.setdefault(element, set()).update(tags)
        return {"remove": [(element, list(tags))]}

    def apply(self, delta):
        # aplica um delta vindo de outra réplica (add/remove)
        if "add" in delta:
            for (e, t) in delta["add"]:
                self.adds.setdefault(e, set()).add(t)
        if "remove" in delta:
            for (e, tags) in delta["remove"]:
                self.removes.setdefault(e, set()).update(tags)

    def value(self):
        # devolve a lista de elementos presentes (adds \\ removes)
        result = []
        for e, tags in self.adds.items():
            removed = self.removes.get(e, set())
            # se existirem tags não removidas, o elemento ainda está presente
            if not tags.issubset(removed):
                result.append(e)
        return result
