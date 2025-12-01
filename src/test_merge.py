import json
import os
from crdt.shoppinglist import ShoppingListCRDT

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_STATE_FILE = os.path.join(BASE_DIR, "server_shopping_lists.json")
OUT = os.path.join(BASE_DIR, "server_shopping_lists_merged_test.json")

print("DEBUG: SERVER_STATE_FILE =", SERVER_STATE_FILE)
try:
    with open(SERVER_STATE_FILE, "r") as f:
        print("DEBUG: conteudo do ficheiro (preview):")
        txt = f.read()
        print(txt[:1000])  # print primeiros 1000 caracteres
        f.seek(0)
        data = json.load(open(SERVER_STATE_FILE))
except FileNotFoundError:
    print(f"Aviso: {SERVER_STATE_FILE} não encontrado — usando estado vazio.")
    data = {}

# preparar instância "servidor" com um item existente
server = ShoppingListCRDT("server")
if data:
    list_id = next(iter(data.keys()))
    existing = data[list_id]
    try:
        server.merge_state(existing)
    except Exception:
        pass
    # escolher um item existente se houver
    items_ids = list(server.items.keys())
    if items_ids:
        iid = items_ids[0]
    else:
        iid = server.add_item("existing-item")
else:
    # criar lista e item inicial
    list_id = "test-list"
    iid = server.add_item("existing-item")
print("Item inicial:", iid)
print("Estado inicial (server):")
print(json.dumps(server.get_state(), indent=2))

# criar duas réplicas que partem do mesmo estado
replicaA = ShoppingListCRDT("replicaA")
replicaB = ShoppingListCRDT("replicaB")
replicaA.merge_state(server.get_state())
replicaB.merge_state(server.get_state())

# operações concorrentes:
# - replicaA: aumenta target +2 e acquired +1
# - replicaB: aumenta target +1 e acquired +2
replicaA.items[iid].set_target(2)
replicaA.items[iid].set_acquired(1)

replicaB.items[iid].set_target(1)
replicaB.items[iid].set_acquired(2)

stateA = replicaA.get_state()
stateB = replicaB.get_state()

print("\nEstado replicaA (após modificações):")
print(json.dumps(stateA, indent=2))
print("\nEstado replicaB (após modificações):")
print(json.dumps(stateB, indent=2))

# efectuar merges no servidor (ordem não importa em state-based)
server.merge_state(stateA)
server.merge_state(stateB)

merged = server.get_state()
print("\nEstado final após merge (server):")
print(json.dumps(merged, indent=2))

# gravar resultado de teste
out_data = data.copy()
out_data[list_id] = merged
with open(OUT, "w") as f:
    json.dump(out_data, f, indent=2)
print(f"\nMerged salvo em: {OUT}")