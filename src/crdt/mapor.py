import uuid

# Map-style observed-remove set
# - permite múltiplas "instâncias" (instance_id) por nome (element)
# - estado: adds: name -> set(instance_id), removes: name -> set(instance_id)
# - merge é por união (state-based)
class MapOR:
    def __init__(self):
        # mapa name -> set(instance_id)
        self.adds = {}
        # mapa name -> set(instance_id) removidas (tombstones)
        self.removes = {}

    def add(self, name, instance_id=None):
        """Adiciona uma instância para o nome. Se instance_id for None, gera um novo UUID.
        Retorna o instance_id usado.
        """
        if instance_id is None:
            instance_id = uuid.uuid4().hex
        self.adds.setdefault(name, set()).add(instance_id)
        return instance_id

    def remove(self, name):
        """Marca todas as instâncias conhecidas do `name` como removidas (tombstone).
        """
        tags = self.adds.get(name, set())
        if tags:
            self.removes.setdefault(name, set()).update(tags)

    def remove_instance(self, name, instance_id):
        """Marca uma instância específica como removida."""
        self.removes.setdefault(name, set()).add(instance_id)

    def instance_ids(self, name):
        """Retorna o conjunto de instance_ids presentes para um dado nome (adds \ removes)."""
        adds = set(self.adds.get(name, set()))
        removes = set(self.removes.get(name, set()))
        return adds - removes

    def keys(self):
        """Nomes que têm pelo menos uma instância presente."""
        return [n for n in self.adds.keys() if self.instance_ids(n)]

    def value(self):
        # compatibilidade com a API antiga: devolve nomes presentes
        return self.keys()

    def get_state(self):
        return {
            "adds": {e: list(tags) for e, tags in self.adds.items()},
            "removes": {e: list(tags) for e, tags in self.removes.items()},
        }

    def merge_state(self, state):
        if not isinstance(state, dict):
            return
        adds = state.get("adds", {}) or {}
        removes = state.get("removes", {}) or {}
        for e, tags in adds.items():
            self.adds.setdefault(e, set()).update(tags or [])
        for e, tags in removes.items():
            self.removes.setdefault(e, set()).update(tags or [])
