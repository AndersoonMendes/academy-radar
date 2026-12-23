# Spec Delta

## Purpose

Transforma conteúdo bruto (avisos do mural, mensagens de WhatsApp, prints, PDFs) em itens acadêmicos estruturados: disciplina, categoria, título, resumo e prazo, com datas relativas resolvidas no fuso `America/Manaus` e ruído descartado.

## ADDED Requirements

### Requirement: Saída estruturada e validada
A interpretação MUST produzir uma resposta em esquema fixo, validada antes de qualquer gravação; uma resposta fora do esquema MUST ser tratada como falha da tentativa, nunca gravada parcialmente.

#### Scenario: Resposta válida
- **WHEN** o modelo devolve uma resposta conforme o esquema
- **THEN** os itens descritos nela são passados à deduplicação e gravados

#### Scenario: Resposta inválida
- **WHEN** o modelo devolve uma categoria fora da lista ou um prazo que não é uma data válida
- **THEN** a tentativa falha, é repetida até o limite e, persistindo, a entrada bruta fica `FAILED`

### Requirement: Vários itens por captura
Uma única captura MUST poder gerar zero, um ou vários itens, por exemplo um cronograma em PDF com várias provas.

#### Scenario: Cronograma com três provas
- **WHEN** um PDF lista P1 em 10/04, P2 em 15/05 e P3 em 20/06 de Cálculo I
- **THEN** são criados três itens `EXAM` em Cálculo I, cada um com seu prazo

### Requirement: Identificação da disciplina
A IA MUST escolher a disciplina somente entre as disciplinas em que o usuário está matriculado, recebendo nome, código e período de cada uma; a sugestão `course_id` do usuário MUST prevalecer sobre a escolha da IA.

#### Scenario: Disciplina citada por apelido
- **WHEN** a mensagem diz "lista de calc pra sexta" e o usuário está matriculado em "Cálculo Diferencial e Integral I"
- **THEN** o item é atribuído a essa disciplina

#### Scenario: Disciplina não identificada
- **WHEN** a mensagem não permite identificar nenhuma das disciplinas do usuário e não há sugestão
- **THEN** o item é atribuído à disciplina pessoal "Geral" do usuário

#### Scenario: Sugestão do usuário
- **WHEN** a captura veio com `course_id` de "Física I"
- **THEN** os itens gerados são atribuídos a "Física I", mesmo que a IA sugira outra disciplina

#### Scenario: Origem Classroom
- **WHEN** a entrada bruta vem do Classroom
- **THEN** a disciplina é a turma de origem, sem escolha pela IA

### Requirement: Classificação em categorias
Cada item MUST receber exatamente uma categoria entre `EXAM`, `ASSIGNMENT`, `LAB`, `MATERIAL` e `ANNOUNCEMENT`, além de um título curto e um resumo de no máximo duas linhas (até 280 caracteres) em PT-BR.

#### Scenario: Prova
- **WHEN** o texto anuncia "P1 de Física dia 12, conteúdo cap. 1 a 4"
- **THEN** o item é `EXAM` com resumo citando o conteúdo

#### Scenario: Relatório de laboratório
- **WHEN** o texto pede "entregar relatório da prática 3 de Química Experimental"
- **THEN** o item é `LAB`

#### Scenario: Aviso sem entrega
- **WHEN** o texto informa "aula de quinta será no auditório"
- **THEN** o item é `ANNOUNCEMENT`

### Requirement: Resolução de datas relativas
A IA MUST receber a data e hora atuais em `America/Manaus` e o dia da semana, e MUST resolver expressões relativas ("sexta", "semana que vem", "amanhã às 14h", "dia 12") para uma data absoluta nesse fuso; o prazo MUST ser gravado como instante com fuso.

#### Scenario: Dia da semana
- **WHEN** a mensagem chega na segunda-feira 07/12/2026 e diz "entregar a lista na sexta"
- **THEN** o prazo é 11/12/2026 às 23:59 em `America/Manaus` (03:59 UTC de 12/12)

#### Scenario: Dia do mês já passado
- **WHEN** em 20/03 a mensagem diz "prova dia 12"
- **THEN** o prazo é 12/04, o próximo dia 12 no futuro

#### Scenario: Horário explícito
- **WHEN** a mensagem diz "amanhã às 14h"
- **THEN** o prazo é o dia seguinte às 14:00 em `America/Manaus`

#### Scenario: Sem horário
- **WHEN** a data não tem horário
- **THEN** o horário padrão é 23:59 em `America/Manaus`

#### Scenario: Sem data
- **WHEN** o conteúdo não menciona prazo
- **THEN** o item fica com `due_date` nulo

### Requirement: Marcação de data inferida
Todo prazo obtido por interpretação de texto ou imagem MUST ser gravado com `is_date_inferred = true` e `is_verified = false`, inclusive quando a data aparece escrita de forma absoluta na mensagem.

#### Scenario: Data relativa
- **WHEN** o prazo foi resolvido a partir de "sexta que vem"
- **THEN** o item tem `is_date_inferred = true` e `is_verified = false`

#### Scenario: Data absoluta em mensagem
- **WHEN** a mensagem diz "prova 15/04"
- **THEN** o item também tem `is_date_inferred = true`, pois a data veio de interpretação de texto

### Requirement: Descarte de conteúdo irrelevante
A IA MUST identificar capturas sem conteúdo acadêmico acionável (cumprimentos, conversas, piadas, figurinhas) e o sistema MUST marcá-las como `IGNORED` sem criar itens.

#### Scenario: Conversa social
- **WHEN** a mensagem é "bom dia pessoal kkk alguém vai no bandejão?"
- **THEN** a entrada fica `IGNORED` e nenhum item é criado

#### Scenario: Mensagem mista
- **WHEN** a mensagem tem conversa e, no meio, "lembrando que a lista 2 é pra quarta"
- **THEN** só o item da lista 2 é criado

### Requirement: Links citados viram anexos
URLs presentes no conteúdo MUST ser extraídas e anexadas ao item correspondente, com tipo deduzido pelo endereço (Drive, PDF, apresentação, imagem ou link genérico).

#### Scenario: Link do Drive em mensagem
- **WHEN** a mensagem traz `https://drive.google.com/file/d/abc/view` junto ao aviso da lista
- **THEN** o item da lista ganha um anexo `storage_provider = GOOGLE_DRIVE` com essa URL

### Requirement: Embedding do item
Todo item criado MUST receber um vetor de 768 dimensões calculado a partir de título, resumo e nome da disciplina, usado na deduplicação.

#### Scenario: Item criado
- **WHEN** um item é gravado
- **THEN** sua coluna `embedding` está preenchida com 768 valores
