"""
Teste das funções de conversão JSON do servidor <-> ShoppingListCRDT.
"""

import sys
import json
sys.path.insert(0, '.')

from crdt.shoppinglist import ShoppingListCRDT


def main():
    print("=" * 60)
    print("TESTE: Conversão JSON Servidor <-> CRDT")
    print("=" * 60)

    # Formato JSON do servidor (como recebido)
    server_json = {
        "name": "New List",
        "name_timestamp": 1764330800.0105674,
        "items": {
            "New Item": {
                "target_qty": 5,
                "acquired_qty": 2,
                "timestamp": 1764330815.8222432
            },
            "Leite": {
                "target_qty": 3,
                "acquired_qty": 1,
                "timestamp": 1764330820.1234567
            }
        }
    }

    print("\n[1] JSON original do servidor:")
    print(json.dumps(server_json, indent=4))

    # --- Converter para CRDT ---
    print("\n[2] Converter para ShoppingListCRDT...")
    shopping_list = ShoppingListCRDT.from_server_json(server_json, "replica_test")

    print("\n[3] Items visíveis no CRDT:")
    for item in shopping_list.visible_items():
        print(f"    - {item['name']}: target={item['target']}, acquired={item['acquired']}, done={item['done']}")

    # --- Fazer algumas operações no CRDT ---
    print("\n[4] Aplicar operações no CRDT...")
    shopping_list.increment_target("Leite", 2)      # target: 3 -> 5
    shopping_list.increment_acquired("New Item", 1) # acquired: 2 -> 3
    shopping_list.add_item("Pão")
    shopping_list.increment_target("Pão", 4)

    print("\n[5] Items visíveis após operações:")
    for item in shopping_list.visible_items():
        print(f"    - {item['name']}: target={item['target']}, acquired={item['acquired']}, done={item['done']}")

    # --- Converter de volta para JSON do servidor ---
    print("\n[6] Converter de volta para JSON do servidor...")
    result_json = shopping_list.to_server_json()

    print("\n[7] JSON resultante:")
    print(json.dumps(result_json, indent=4))

    # --- Verificação ---
    print("\n" + "=" * 60)
    print("VERIFICAÇÃO")
    print("=" * 60)

    expected = {
        "Leite": {"target_qty": 5, "acquired_qty": 1},
        "New Item": {"target_qty": 5, "acquired_qty": 3},
        "Pão": {"target_qty": 4, "acquired_qty": 0},
    }

    all_ok = True
    for name, exp in expected.items():
        actual = result_json["items"].get(name, {})
        target_ok = actual.get("target_qty") == exp["target_qty"]
        acquired_ok = actual.get("acquired_qty") == exp["acquired_qty"]
        
        status = "✓" if (target_ok and acquired_ok) else "✗"
        print(f"\n{status} Item '{name}':")
        print(f"    Esperado:  target_qty={exp['target_qty']}, acquired_qty={exp['acquired_qty']}")
        print(f"    Obtido:    target_qty={actual.get('target_qty')}, acquired_qty={actual.get('acquired_qty')}")
        
        if not (target_ok and acquired_ok):
            all_ok = False

    print("\n" + "=" * 60)
    if all_ok:
        print("✓ SUCESSO: Conversão JSON <-> CRDT funciona corretamente!")
    else:
        print("✗ FALHA: Algo não está correto na conversão!")
    print("=" * 60)


if __name__ == "__main__":
    main()
