# Spec Delta

## Purpose

Mostra ao estudante o que importa agora (prazos dos próximos 7 dias, datas a confirmar) e permite organizar os itens das suas disciplinas em um Kanban pessoal.

## ADDED Requirements

### Requirement: Visibilidade por matrícula
Os endpoints de itens e painel MUST considerar somente itens de disciplinas em que o usuário está matriculado; um item de outra disciplina MUST ser tratado como inexistente.

#### Scenario: Item de disciplina alheia
- **WHEN** o usuário chama `PATCH /api/items/{id}/state` para um item de disciplina em que não está matriculado
- **THEN** o sistema responde 404

### Requirement: Estado Kanban pessoal
Cada usuário MUST ter seu próprio estado Kanban por item (`INBOX`, `TODO`, `DOING`, `DONE`, `ARCHIVED`); um item sem estado registrado para o usuário MUST ser tratado como `INBOX`.

#### Scenario: Item novo de colega
- **WHEN** um colega captura um item em uma disciplina compartilhada
- **THEN** o item aparece para o usuário com estado `INBOX`

#### Scenario: Estados independentes
- **WHEN** o usuário move um item para `DONE`
- **THEN** o estado do mesmo item para os colegas não muda

### Requirement: Atualização de estado e notas
O sistema MUST permitir em `PATCH /api/items/{id}/state` alterar `kanban_status` e `personal_notes` do usuário autenticado, registrando a hora da alteração.

#### Scenario: Mover para Fazendo
- **WHEN** o usuário envia `kanban_status = DOING`
- **THEN** o estado passa a `DOING` e `updated_at` é atualizado

#### Scenario: Nota pessoal
- **WHEN** o usuário envia `personal_notes = "estudar cap. 3 antes"`
- **THEN** a nota é guardada e só ele a vê

#### Scenario: Status inválido
- **WHEN** o usuário envia `kanban_status = "LATER"`
- **THEN** o sistema responde 422

### Requirement: Listagem filtrada de itens
`GET /api/items` MUST devolver os itens visíveis ao usuário com o estado Kanban dele, cor da disciplina e anexos, aceitando filtros combináveis por `course_id`, `category` e `status`, e ordenando por prazo (sem prazo por último).

#### Scenario: Filtro por disciplina e categoria
- **WHEN** o usuário pede `?course_id=<Cálculo>&category=EXAM`
- **THEN** só as provas de Cálculo são devolvidas

#### Scenario: Filtro por status
- **WHEN** o usuário pede `?status=INBOX`
- **THEN** são devolvidos os itens que estão em `INBOX` para ele, incluindo os que nunca tiveram estado registrado

#### Scenario: Arquivados ocultos por padrão
- **WHEN** o usuário lista sem filtro de status
- **THEN** itens `ARCHIVED` não aparecem

### Requirement: Confirmação de data inferida
O sistema MUST permitir em `PATCH /api/items/{id}/verify-date` que um usuário matriculado confirme o prazo inferido ou o corrija; o item MUST passar a `is_verified = true`, valendo para todos os matriculados.

#### Scenario: Confirmar como está
- **WHEN** o usuário envia a confirmação sem novo prazo
- **THEN** o item mantém o prazo, passa a `is_verified = true` e sai dos alertas de confirmação

#### Scenario: Corrigir o prazo
- **WHEN** o usuário envia `due_date = "2026-12-14T18:00:00-04:00"`
- **THEN** o item passa a ter esse prazo e `is_verified = true`

#### Scenario: Remover prazo
- **WHEN** o usuário envia `due_date = null` explicitamente
- **THEN** o item fica sem prazo e `is_verified = true`

### Requirement: Painel de urgência
`GET /api/dashboard` MUST devolver métricas rápidas, os itens urgentes e os alertas de confirmação, calculando "hoje" e "próximos 7 dias" em `America/Manaus` e desconsiderando itens `DONE` ou `ARCHIVED` do usuário.

#### Scenario: Itens urgentes
- **WHEN** existem itens com prazo entre agora e 7 dias à frente
- **THEN** eles aparecem em `urgent`, ordenados por prazo, cada um com a marca `is_date_inferred` e `is_verified`

#### Scenario: Itens atrasados
- **WHEN** um item não concluído tem prazo já passado nas últimas 72 horas
- **THEN** ele aparece em `urgent` marcado como atrasado

#### Scenario: Alertas de confirmação
- **WHEN** existem itens futuros com `is_date_inferred = true` e `is_verified = false`
- **THEN** eles aparecem em `pending_verification`

#### Scenario: Métricas
- **WHEN** o usuário abre o painel
- **THEN** a resposta inclui contagens de itens que vencem hoje, que vencem em 7 dias, em `INBOX`, aguardando confirmação e de capturas ainda em processamento

#### Scenario: Item concluído
- **WHEN** o usuário marcou um item urgente como `DONE`
- **THEN** ele não aparece em `urgent` nem conta nas métricas de prazo
