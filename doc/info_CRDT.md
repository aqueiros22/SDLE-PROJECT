# Shopping List CRDT

Este CRDT vai adotar uma abordagem híbrida de State e Delta CRDTs, pelo que quando é alterada a lista de compras:
- Apenas são passados os items alterados (Delta CRDT)
- São passados todos os atributos do item (State CRDT)

## Composição do CRDT

O conjunto de items na lista é gerido por **OR-Set** (observed-removed set)
Cada item da lista tem um ID único e as seguintes abordagens CRDT para cada atributo:
- name -> **LWW** (last writer wins) 
- acquired_qty -> **PN-Counter** (check if >=0)
- target_qty -> **PN-Counter** (check if >=1)

