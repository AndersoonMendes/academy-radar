# Spec Delta

## Purpose

Reúne em um só lugar os PDFs, slides, imagens e links das disciplinas do estudante, vindos do Classroom ou de capturas, agrupados por disciplina.

## ADDED Requirements

### Requirement: Biblioteca agrupada por disciplina
`GET /api/materials` MUST devolver os anexos de itens das disciplinas do usuário agrupados por disciplina, com nome e cor da disciplina, e para cada anexo título, tipo, provedor, URL, item de origem e data.

#### Scenario: Duas disciplinas com materiais
- **WHEN** o usuário tem PDFs em Cálculo I e slides em Física I
- **THEN** a resposta tem dois grupos, cada um com seus anexos, mais recentes primeiro

#### Scenario: Disciplina sem materiais
- **WHEN** uma disciplina do usuário não tem anexos
- **THEN** ela não aparece como grupo

#### Scenario: Materiais de disciplina alheia
- **WHEN** existem anexos em disciplinas em que o usuário não está matriculado
- **THEN** eles não aparecem

### Requirement: Filtros da biblioteca
A biblioteca MUST aceitar filtro por `course_id`, por `file_type` e busca textual `q` no título do anexo e no título do item.

#### Scenario: Só PDFs
- **WHEN** o usuário pede `?file_type=PDF`
- **THEN** só anexos PDF são devolvidos

#### Scenario: Busca
- **WHEN** o usuário pede `?q=derivadas`
- **THEN** são devolvidos anexos cujo título ou título do item contém "derivadas", sem diferenciar maiúsculas e acentos

### Requirement: URLs sem duplicatas no grupo
Dentro de um grupo de disciplina, a mesma URL MUST aparecer uma única vez, mesmo que esteja anexada a mais de um item.

#### Scenario: Mesmo PDF em dois itens
- **WHEN** o mesmo link do Drive está anexado a dois itens de Cálculo I
- **THEN** a biblioteca mostra um único anexo para essa URL, referenciando o item mais recente
