"""
Teste de merge CRDT com duas réplicas.
Cada réplica adiciona itens com o mesmo nome mas diferentes quantidades.
Objetivo: verificar se os contadores são somados corretamente após merge.
"""

import sys
sys.path.insert(0, '.')

from crdt.shoppinglist import ShoppingListCRDT


def print_items(label, shopping_list):
    print(f"\n=== {label} ===")
    items = shopping_list.visible_items()
    if not items:
        print("  (lista vazia)")
    for item in items:
        print(f"  - {item['name']}: target={item['target']}, acquired={item['acquired']}, done={item['done']}")


def main():
    print("=" * 60)
    print("TESTE: Merge de 2 réplicas com itens do mesmo nome")
    print("=" * 60)

    # Criar duas réplicas independentes
    replica_a = ShoppingListCRDT("replica_A")
    replica_b = ShoppingListCRDT("replica_B")

    # --- Réplica A: adiciona "leite" e "pão" com certas quantidades ---
    print("\n[Réplica A] Adiciona itens...")
    replica_a.add_item("leite")
    replica_a.increment_target("leite", 3)   # target = 3
    replica_a.increment_acquired("leite", 1) # acquired = 1

    replica_a.add_item("pão")
    replica_a.increment_target("pão", 2)     # target = 2
    replica_a.increment_acquired("pão", 2)   # acquired = 2 (done!)

    print_items("Réplica A (antes do merge)", replica_a)

    # --- Réplica B: adiciona "leite" e "pão" com quantidades diferentes ---
    print("\n[Réplica B] Adiciona itens...")
    replica_b.add_item("leite")
    replica_b.increment_target("leite", 2)   # target = 2
    replica_b.increment_acquired("leite", 2) # acquired = 2

    replica_b.add_item("pão")
    replica_b.increment_target("pão", 5)     # target = 5
    replica_b.increment_acquired("pão", 1)   # acquired = 1

    print_items("Réplica B (antes do merge)", replica_b)

    # --- Fazer merge bidireccional ---
    print("\n" + "-" * 60)
    print("A FAZER MERGE...")
    print("-" * 60)

    # Obter estados
    state_a = replica_a.get_state()
    state_b = replica_b.get_state()

    # Merge A <- B
    replica_a.merge_state(state_b)
    # Merge B <- A
    replica_b.merge_state(state_a)

    # --- Verificar resultados ---
    print_items("Réplica A (após merge)", replica_a)
    print_items("Réplica B (após merge)", replica_b)

    # --- Verificar convergência ---
    print("\n" + "=" * 60)
    print("VERIFICAÇÃO DE CONVERGÊNCIA")
    print("=" * 60)

    items_a = {i['name']: i for i in replica_a.visible_items()}
    items_b = {i['name']: i for i in replica_b.visible_items()}

    # Valores esperados (soma dos contadores):
    # leite: target = 3+2 = 5, acquired = 1+2 = 3
    # pão:   target = 2+5 = 7, acquired = 2+1 = 3
    expected = {
        "leite": {"target": 5, "acquired": 3},
        "pão":   {"target": 7, "acquired": 3},
    }

    all_ok = True
    for name, exp in expected.items():
        a_item = items_a.get(name, {})
        b_item = items_b.get(name, {})
        
        a_ok = a_item.get('target') == exp['target'] and a_item.get('acquired') == exp['acquired']
        b_ok = b_item.get('target') == exp['target'] and b_item.get('acquired') == exp['acquired']
        converged = a_ok and b_ok
        
        status = "✓" if converged else "✗"
        print(f"\n{status} Item '{name}':")
        print(f"    Esperado:  target={exp['target']}, acquired={exp['acquired']}")
        print(f"    Réplica A: target={a_item.get('target')}, acquired={a_item.get('acquired')}")
        print(f"    Réplica B: target={b_item.get('target')}, acquired={b_item.get('acquired')}")
        
        if not converged:
            all_ok = False

    print("\n" + "=" * 60)
    if all_ok:
        print("✓ SUCESSO: As réplicas convergiram corretamente!")
    else:
        print("✗ FALHA: As réplicas NÃO convergiram!")
    print("=" * 60)


if __name__ == "__main__":
    main()
