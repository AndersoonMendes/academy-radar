# Spec Delta

## Purpose

Mantém as disciplinas em que cada estudante está matriculado, importadas do Classroom ou criadas à mão, e permite que colegas compartilhem a mesma turma por um código de convite curto.

## ADDED Requirements

### Requirement: Listagem das disciplinas do usuário
O sistema MUST listar em `GET /api/courses` somente as disciplinas em que o usuário autenticado tem matrícula, com nome, código, período, código de convite, papel do usuário e cor.

#### Scenario: Usuário com duas matrículas
- **WHEN** o usuário matriculado em "Cálculo I" e "Física I" chama `GET /api/courses`
- **THEN** a resposta traz exatamente essas duas disciplinas, cada uma com `role` e `color_hex` da matrícula dele

#### Scenario: Disciplina de outro usuário não aparece
- **WHEN** existe uma disciplina na qual o usuário não está matriculado
- **THEN** ela não aparece na listagem desse usuário

### Requirement: Importação de disciplinas do Classroom
O sistema MUST importar as disciplinas ativas do Classroom em que o usuário é aluno, reaproveitando a disciplina já existente com o mesmo `classroom_course_id` em vez de criar outra.

#### Scenario: Disciplina nova no Classroom
- **WHEN** a importação encontra uma turma do Classroom ainda não registrada
- **THEN** o sistema cria a disciplina com `classroom_course_id`, nome e período vindos do Classroom, gera um `invite_code` e matricula o usuário como `STUDENT`

#### Scenario: Colega já importou a mesma turma
- **WHEN** a importação encontra uma turma cujo `classroom_course_id` já existe por causa de outro usuário
- **THEN** o sistema não cria disciplina nova e apenas matricula o usuário atual nela

#### Scenario: Reimportação
- **WHEN** o usuário importa novamente e já está matriculado
- **THEN** nenhuma matrícula ou disciplina duplicada é criada

### Requirement: Criação manual de disciplina
O sistema MUST permitir criar uma disciplina sem Classroom informando nome e, opcionalmente, código e período; o criador MUST ficar matriculado como `CURATOR`.

#### Scenario: Criação válida
- **WHEN** o usuário envia `POST /api/courses` com `name = "Algoritmos"`
- **THEN** o sistema cria a disciplina com `classroom_course_id` nulo e `invite_code` único, matricula o criador como `CURATOR` e devolve a disciplina criada

#### Scenario: Nome ausente
- **WHEN** o usuário envia `POST /api/courses` sem nome ou com nome vazio
- **THEN** o sistema responde 422 com mensagem de validação em PT-BR

### Requirement: Código de convite da turma
Cada disciplina MUST ter um `invite_code` único, curto (6 a 8 caracteres), sem ambiguidade visual (sem `0/O`, `1/I/L`) e indiferente a maiúsculas na entrada.

#### Scenario: Unicidade
- **WHEN** duas disciplinas são criadas
- **THEN** seus códigos de convite são diferentes

#### Scenario: Entrada indiferente a caixa
- **WHEN** o código é `K7QX2M` e o colega digita `k7qx2m`
- **THEN** o sistema o reconhece como o mesmo código

### Requirement: Entrar na turma por convite
O sistema MUST permitir que um usuário se matricule como `STUDENT` em uma disciplina existente informando o código de convite em `POST /api/courses/join`.

#### Scenario: Código válido
- **WHEN** o usuário envia um código de convite existente
- **THEN** o sistema o matricula como `STUDENT` e ele passa a ver os itens e materiais dessa disciplina

#### Scenario: Código inexistente
- **WHEN** o usuário envia um código que não existe
- **THEN** o sistema responde 404 com código `INVITE_NOT_FOUND`

#### Scenario: Já matriculado
- **WHEN** o usuário já está matriculado na disciplina do código
- **THEN** o sistema responde com sucesso sem criar matrícula duplicada

### Requirement: Cor da disciplina por usuário
Cada matrícula MUST ter uma cor hexadecimal atribuída automaticamente de uma paleta fixa ao matricular, e o usuário MUST poder alterá-la para a sua própria visão.

#### Scenario: Cor automática
- **WHEN** um usuário é matriculado em uma disciplina
- **THEN** a matrícula recebe uma cor da paleta, preferindo uma que o usuário ainda não use

#### Scenario: Alterar cor
- **WHEN** o usuário envia `PATCH /api/courses/{id}/enrollment` com `color_hex = "#2563EB"`
- **THEN** só a matrícula dele muda de cor; colegas mantêm as próprias cores

#### Scenario: Cor inválida
- **WHEN** o valor enviado não está no formato `#RRGGBB`
- **THEN** o sistema responde 422

### Requirement: Disciplina pessoal "Geral"
Cada usuário MUST ter uma disciplina pessoal "Geral", criada sob demanda e não compartilhável por convite, que recebe capturas cuja disciplina não pôde ser identificada.

#### Scenario: Criação sob demanda
- **WHEN** uma captura do usuário não é atribuída a nenhuma disciplina
- **THEN** o sistema usa a disciplina "Geral" do usuário, criando-a se ainda não existir

#### Scenario: Convite bloqueado
- **WHEN** outro usuário tenta entrar com o código de convite da disciplina "Geral" de alguém
- **THEN** o sistema responde 404 com código `INVITE_NOT_FOUND`
