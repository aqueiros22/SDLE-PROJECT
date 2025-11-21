# Shopping List CRDT

Este CRDT vai adotar uma abordagem híbrida de State e Delta CRDTs, pelo que quando é alterada a lista de compras:
- Apenas são passados os items alterados (Delta CRDT)
- São passados todos os atributos do item (State CRDT)

## Composição do CRDT

O conjunto de items na lista é gerido por **OR-Set** (observed-removed set)
Cada item da lista tem um ID único e as seguintes abordagens CRDT para cada atributo:
- name -> **LWW** (last writer wins) 
- acquired_qty -> **PN-Counter** (psotive-negative counter)
- target_qty -> *por decidir ainda*

### Target Quantity

Alteracões ao parametro target quantity pode ser visto de duas formas:

- Como um overwrite de um valor específico, em que a quantidade vai adotar um valor semântico, devendo ser resolvida com **LWW**

- Como um incremento ou decremento de um valor, em que tal como para a acquired_qty deve ser resolvida com **PN-Counters**

Há ainda a opção de disponibilizar na UI estes dois tipos diferentes de alterações, tomando uma abordagem mista ao CRDT dependendo da intenção da alteração feita pelo utilizador, mas esta abordagem seria muito mais complexa, e teria de ser analizada em detalhe.