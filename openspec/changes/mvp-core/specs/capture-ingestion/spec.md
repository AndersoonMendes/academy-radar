# Spec Delta

## Purpose

Recebe as capturas manuais do estudante (texto encaminhado do WhatsApp, print de quadro ou aviso, PDF de cronograma ou lista), guarda o conteúdo bruto e o processa em segundo plano, com status consultável.

## ADDED Requirements

### Requirement: Endpoint único de captura
O sistema MUST aceitar em `POST /api/ingest/manual` (multipart) um texto, uma imagem ou um PDF, com o campo opcional `course_id` como sugestão de disciplina, e MUST exigir pelo menos texto ou arquivo.

#### Scenario: Texto encaminhado do WhatsApp
- **WHEN** o usuário envia apenas `text` com uma mensagem copiada do grupo da turma
- **THEN** o sistema registra uma entrada bruta `WHATSAPP` com o texto, status `PENDING`, e responde 202 com o `id` da entrada

#### Scenario: Texto digitado sem formato de WhatsApp
- **WHEN** o texto enviado não tem marcas de mensagem de WhatsApp (data, hora e remetente no início da linha)
- **THEN** a entrada bruta é registrada como `MANUAL_TEXT`

#### Scenario: PDF de cronograma
- **WHEN** o usuário envia um arquivo `application/pdf`
- **THEN** o sistema guarda o arquivo, registra uma entrada bruta `PDF_UPLOAD` e responde 202

#### Scenario: Print de aviso
- **WHEN** o usuário envia uma imagem PNG, JPEG ou WEBP
- **THEN** o sistema guarda a imagem, registra uma entrada bruta `MANUAL_TEXT` que referencia a imagem e responde 202

#### Scenario: Requisição vazia
- **WHEN** a requisição não tem texto nem arquivo
- **THEN** o sistema responde 422 com mensagem em PT-BR

#### Scenario: Disciplina sugerida sem matrícula
- **WHEN** `course_id` aponta para uma disciplina em que o usuário não está matriculado
- **THEN** o sistema responde 403 e não registra a entrada

### Requirement: Limites de arquivo
O sistema MUST recusar arquivos acima de 15 MB, PDFs com mais de 50 páginas e tipos de arquivo diferentes de PDF, PNG, JPEG ou WEBP.

#### Scenario: Arquivo grande demais
- **WHEN** o usuário envia um PDF de 20 MB
- **THEN** o sistema responde 413 com mensagem em PT-BR e nada é registrado

#### Scenario: Tipo não suportado
- **WHEN** o usuário envia um `.docx`
- **THEN** o sistema responde 415 com a lista de tipos aceitos

### Requirement: Extração de texto de PDF
Para PDFs, o sistema MUST extrair o texto das páginas antes da interpretação; se o PDF não tiver texto extraível (digitalizado), o sistema MUST enviar o próprio documento ao modelo multimodal em vez de falhar.

#### Scenario: PDF com texto
- **WHEN** o PDF enviado tem camada de texto
- **THEN** o texto extraído é usado na interpretação e guardado em `extracted_text` do anexo do item resultante

#### Scenario: PDF digitalizado
- **WHEN** o PDF não tem texto extraível
- **THEN** a interpretação usa o conteúdo visual do documento e o anexo fica com `extracted_text` nulo

### Requirement: Arquivo enviado vira anexo do item
Quando uma captura com arquivo gera ou atualiza um item, o arquivo MUST ser anexado a esse item com `storage_provider = LOCAL_UPLOAD` e uma URL servida pela API somente a usuários matriculados na disciplina.

#### Scenario: Download por colega matriculado
- **WHEN** um colega matriculado na mesma disciplina abre a URL do anexo
- **THEN** o arquivo é entregue

#### Scenario: Download por não matriculado
- **WHEN** um usuário sem matrícula na disciplina abre a URL do anexo
- **THEN** o sistema responde 404

### Requirement: Processamento assíncrono com status
O processamento de cada entrada bruta MUST ocorrer fora da requisição HTTP, e o sistema MUST expor em `GET /api/ingest/{id}` o status (`PENDING`, `PROCESSED`, `FAILED`, `IGNORED`), os itens criados ou atualizados e, em falha, uma mensagem em PT-BR.

#### Scenario: Processamento concluído
- **WHEN** a interpretação de uma captura gera um item
- **THEN** a entrada passa a `PROCESSED` e o status lista o item com a indicação `created` ou `merged`

#### Scenario: Mensagem irrelevante
- **WHEN** a IA conclui que a captura não tem conteúdo acadêmico útil
- **THEN** a entrada passa a `IGNORED`, nenhum item é criado e o status explica o motivo

#### Scenario: Falha após novas tentativas
- **WHEN** a interpretação falha por erro transitório em todas as tentativas
- **THEN** a entrada passa a `FAILED` com a mensagem de erro

#### Scenario: Entrada de outro usuário
- **WHEN** o usuário consulta o status de uma entrada criada por outro usuário
- **THEN** o sistema responde 404

### Requirement: Reprocessamento de captura com falha
O sistema MUST permitir reenfileirar uma entrada `FAILED` do próprio usuário via `POST /api/ingest/{id}/retry`.

#### Scenario: Retry de falha
- **WHEN** o usuário pede retry de uma entrada `FAILED`
- **THEN** ela volta a `PENDING` e é processada de novo

#### Scenario: Retry de entrada já processada
- **WHEN** o usuário pede retry de uma entrada `PROCESSED` ou `IGNORED`
- **THEN** o sistema responde 409

### Requirement: IA não configurada
Quando a chave da API do Gemini não estiver configurada, o sistema MUST recusar novas capturas com resposta clara em vez de aceitá-las e deixá-las presas.

#### Scenario: Captura sem chave de IA
- **WHEN** `GEMINI_API_KEY` está ausente e o usuário envia uma captura
- **THEN** o sistema responde 503 com código `AI_NOT_CONFIGURED` e mensagem em PT-BR indicando a variável que falta
