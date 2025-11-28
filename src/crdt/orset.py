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
        # gera uma tag única para esta adição (state change local)
        tag = uuid.uuid4().hex
        self.adds.setdefault(element, set()).add(tag)

    def remove(self, element):
        # marca todas as tags conhecidas do elemento como removidas (tombstone)
        tags = self.adds.get(element, set())
        self.removes.setdefault(element, set()).update(tags)

    def get_state(self):
        # retorna estado serializável (listas em vez de sets)
        return {
            "adds": {e: list(tags) for e, tags in self.adds.items()},
            "removes": {e: list(tags) for e, tags in self.removes.items()},
        }

    def merge_state(self, state):
        # mescla estados state-based por união das tags
        if not isinstance(state, dict):
            return
        adds = state.get("adds", {}) or {}
        removes = state.get("removes", {}) or {}
        for e, tags in adds.items():
            self.adds.setdefault(e, set()).update(tags or [])
        for e, tags in removes.items():
            self.removes.setdefault(e, set()).update(tags or [])
    
    def value(self):
        # devolve a lista de elementos presentes (adds \ removes)
        result = []
        for e, tags in self.adds.items():
            removed = self.removes.get(e, set())
            # se existirem tags não removidas, o elemento ainda está presente
            if not tags.issubset(removed):
                result.append(e)
        return result
