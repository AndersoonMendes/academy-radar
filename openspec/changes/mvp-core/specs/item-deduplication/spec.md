# Spec Delta

## Purpose

Evita que o mesmo prazo ou material apareça repetido quando chega por mais de um caminho (Classroom, grupo de WhatsApp, PDF, colegas diferentes), mesclando novidades no card existente.

## ADDED Requirements

### Requirement: Detecção de item equivalente
Antes de criar um item, o sistema MUST procurar na mesma disciplina, entre itens criados nos últimos 7 dias, candidatos por similaridade de cosseno dos embeddings. Só itens com similaridade acima de 0,90 MUST ser considerados. O sistema MUST percorrer esses candidatos do mais semelhante para o menos e tratar como o mesmo item o primeiro que nenhuma trava de equivalência vetar.

#### Scenario: Mesmo aviso por outra fonte
- **WHEN** o Classroom já gerou "Lista 3 de Cálculo" há 2 dias e chega pelo WhatsApp "galera, a lista 3 de calc tá no classroom" com similaridade 0,94
- **THEN** nenhum item novo é criado e a entrada é associada ao item existente como `merged`

#### Scenario: Candidato vetado não esconde o equivalente
- **WHEN** chega "Lista 4 - integrais", o item mais semelhante é "Lista 3 de Cálculo" e o segundo, também acima de 0,90, é "Lista 4 de Cálculo"
- **THEN** a "Lista 3" é vetada e a entrada é mesclada na "Lista 4"

#### Scenario: Assunto parecido em outra disciplina
- **WHEN** existe "Lista 3" em Cálculo I e chega "Lista 3" de Física I
- **THEN** a busca não considera Cálculo I e um novo item é criado em Física I

#### Scenario: Item antigo
- **WHEN** o item semelhante foi criado há 10 dias
- **THEN** ele não é considerado e um novo item é criado

#### Scenario: Similaridade no limite
- **WHEN** a maior similaridade encontrada é 0,90 ou menor
- **THEN** um novo item é criado

### Requirement: Travas de equivalência
Como a similaridade não distingue itens irmãos (ver design D7), o sistema MUST NOT mesclar dois itens quando:
- os títulos numeram o mesmo tipo de coisa com números diferentes ("prova" = "p", "laboratório" = "lab"); ou
- os dois têm prazo e os prazos diferem em mais de 1 dia.

#### Scenario: Provas diferentes
- **WHEN** existe "P1 de Cálculo I" e chega "Prova 2 de Cálculo I" com similaridade 0,949
- **THEN** um novo item é criado

#### Scenario: Mesmo item com títulos escritos de outro jeito
- **WHEN** existe "P2 de Cálculo Diferencial" e chega "Prova 2 - Cálculo I" com similaridade 0,94
- **THEN** a entrada é mesclada no item existente

#### Scenario: Prazos distantes
- **WHEN** os dois itens têm prazo e as datas diferem em 7 dias
- **THEN** um novo item é criado

#### Scenario: Horário diferente no mesmo dia
- **WHEN** o item existente tem prazo inferido às 23:59 e a captura equivalente traz o mesmo dia às 18:00
- **THEN** a entrada é mesclada, e a regra de precedência de prazos decide qual horário fica

### Requirement: Mesclagem no item existente
Ao detectar equivalência, o sistema MUST adicionar ao item existente os anexos novos (sem repetir URL já anexada) e MUST NOT sobrescrever título, categoria ou resumo.

#### Scenario: Novo link
- **WHEN** a captura equivalente traz um link de PDF que o item ainda não tem
- **THEN** o link é anexado ao item existente

#### Scenario: Link repetido
- **WHEN** a captura equivalente traz uma URL que já é anexo do item
- **THEN** nenhum anexo novo é criado

### Requirement: Precedência de prazos na mesclagem
Na mesclagem, um prazo oficial ou verificado MUST prevalecer sobre um prazo inferido; um prazo inferido só MUST preencher o item quando ele não tiver prazo. Como as travas de equivalência impedem a mesclagem de prazos a mais de 1 dia de distância, a substituição só corrige o horário dentro do mesmo dia. Uma data inferida na semana errada gera um card separado, visível ao estudante, em vez de ser corrigida em silêncio.

#### Scenario: Oficial substitui inferido
- **WHEN** o item existente tem prazo inferido não verificado e chega a atividade do Classroom equivalente com prazo oficial
- **THEN** o item passa a ter o prazo oficial com `is_date_inferred = false` e `is_verified = true`

#### Scenario: Inferido não substitui verificado
- **WHEN** o item existente tem prazo verificado e a captura equivalente traz outro prazo inferido
- **THEN** o prazo do item não muda

#### Scenario: Item sem prazo
- **WHEN** o item existente não tem prazo e a captura equivalente traz um prazo inferido
- **THEN** o item recebe esse prazo com `is_date_inferred = true`

### Requirement: Itens de um mesmo lote não se mesclam entre si
Os vários itens gerados por uma mesma captura MUST NOT ser mesclados uns com os outros.

#### Scenario: Cronograma com provas parecidas
- **WHEN** um cronograma gera "P1 de Cálculo" e "P2 de Cálculo" com alta similaridade entre si
- **THEN** os dois itens são criados separadamente
