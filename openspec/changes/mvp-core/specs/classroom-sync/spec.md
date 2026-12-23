# Spec Delta

## Purpose

Traz para o Radar Acadêmico, sob demanda do usuário, as atividades, os avisos do mural e os materiais das turmas do Google Classroom, sem duplicar o que já foi lido e sem baixar os arquivos do Drive.

## ADDED Requirements

### Requirement: Disparo da sincronização
O sistema MUST aceitar `POST /api/sync/classroom` de um usuário com Classroom conectado, importar as disciplinas e enfileirar a leitura do conteúdo, respondendo sem esperar o processamento terminar.

#### Scenario: Sincronização aceita
- **WHEN** um usuário com token do Google válido chama `POST /api/sync/classroom`
- **THEN** o sistema responde 202 com um identificador da sincronização e o número de disciplinas encontradas, e o processamento segue em segundo plano

#### Scenario: Usuário sem Classroom conectado
- **WHEN** um usuário que entrou pelo modo dev, ou sem token do Google, chama a sincronização
- **THEN** o sistema responde 409 com código `CLASSROOM_NOT_CONNECTED` e mensagem em PT-BR orientando a entrar com o Google

#### Scenario: OAuth não configurado no servidor
- **WHEN** as credenciais OAuth do Google não estão configuradas no servidor
- **THEN** o sistema responde 503 com código `OAUTH_NOT_CONFIGURED`

#### Scenario: Consulta do andamento
- **WHEN** o usuário consulta `GET /api/sync/classroom/{id}`
- **THEN** o sistema informa o estado (`RUNNING`, `DONE`, `FAILED`) e as contagens de registros novos, ignorados por já existirem e com falha

### Requirement: Leitura das três fontes do Classroom
Para cada disciplina importada, a sincronização MUST ler as atividades (`courseWork`), os avisos do mural (`announcements`) e os materiais (`courseWorkMaterials`), registrando cada um como entrada bruta com o tipo de origem correspondente.

#### Scenario: Atividade
- **WHEN** a turma tem uma atividade publicada
- **THEN** é registrada uma entrada bruta `CLASSROOM_WORK` com o identificador do Classroom como `external_id`

#### Scenario: Aviso solto no mural
- **WHEN** a turma tem um aviso no mural
- **THEN** é registrada uma entrada bruta `CLASSROOM_ANNOUNCEMENT` e o texto passa pela interpretação da IA, que pode extrair prazo dele ou descartá-lo

#### Scenario: Material
- **WHEN** a turma tem um material publicado
- **THEN** é criado um item de categoria `MATERIAL` na disciplina, com seus anexos

### Requirement: Idempotência por origem e identificador externo
O sistema MUST NOT criar uma segunda entrada bruta para o mesmo par `(source_type, external_id)`, nem quando o mesmo usuário sincroniza de novo, nem quando um colega da mesma turma sincroniza.

#### Scenario: Segunda sincronização
- **WHEN** o usuário sincroniza duas vezes sem mudanças no Classroom
- **THEN** a segunda execução não cria entradas brutas nem itens novos e conta os registros como já existentes

#### Scenario: Colega sincroniza a mesma turma
- **WHEN** um colega matriculado na mesma turma sincroniza depois
- **THEN** ele passa a ver os itens já criados, sem duplicatas

### Requirement: Dados oficiais do Classroom prevalecem
Itens vindos de atividades do Classroom MUST usar o título e o prazo oficiais da atividade, com `is_date_inferred = false` e `is_verified = true`; a IA só contribui com categoria e resumo.

#### Scenario: Atividade com prazo
- **WHEN** uma atividade tem `dueDate` 15/03 e `dueTime` 23:59 no Classroom
- **THEN** o item tem esse prazo exato, convertido corretamente para o instante UTC, sem marca de data inferida

#### Scenario: Atividade sem prazo
- **WHEN** uma atividade não tem prazo no Classroom
- **THEN** o item fica com `due_date` nulo e não aparece no Radar Urgente

### Requirement: Anexos como links, sem download
Arquivos do Drive, links, vídeos e formulários anexados no Classroom MUST virar anexos do item apenas com título, tipo e URL, com provedor `GOOGLE_DRIVE` ou `EXTERNAL_URL`; o conteúdo dos arquivos MUST NOT ser baixado.

#### Scenario: PDF no Drive
- **WHEN** uma atividade tem anexado um PDF do Drive
- **THEN** o item ganha um anexo `file_type = PDF`, `storage_provider = GOOGLE_DRIVE` com o link de visualização do Drive e `extracted_text` nulo

#### Scenario: Apresentação no Drive
- **WHEN** o anexo é uma apresentação do Google Slides ou um `.pptx`
- **THEN** o anexo tem `file_type = SLIDE`

#### Scenario: Link externo
- **WHEN** o anexo é um link ou vídeo do YouTube
- **THEN** o anexo tem `file_type = LINK` e `storage_provider = EXTERNAL_URL`

### Requirement: Falha isolada por registro
Uma falha ao processar um registro do Classroom MUST marcar somente aquela entrada bruta como `FAILED` e MUST NOT interromper o restante da sincronização.

#### Scenario: Um aviso falha na IA
- **WHEN** a interpretação de um aviso falha após as novas tentativas
- **THEN** esse aviso fica `FAILED` e os demais registros da turma continuam sendo processados
