# Spec Delta

## Purpose

Garante um ambiente local reproduzível para o Radar Acadêmico e um comportamento explícito, em vez de falhas obscuras, quando a chave da IA ou as credenciais OAuth não estão configuradas.

## ADDED Requirements

### Requirement: Ambiente local reproduzível
O repositório MUST subir banco PostgreSQL 16 com a extensão `vector` habilitada e Redis 7 com um único comando de Docker Compose, e MUST trazer um `.env.example` com todas as variáveis usadas, cada uma comentada.

#### Scenario: Primeira subida
- **WHEN** um desenvolvedor copia `.env.example` para `.env` e sobe o Compose
- **THEN** o banco aceita conexões com a extensão `vector` disponível e o Redis responde a `PING`

### Requirement: Inicialização sem integrações opcionais
A API MUST iniciar mesmo sem `GEMINI_API_KEY` ou sem credenciais OAuth do Google, registrando no log de inicialização um aviso em PT-BR para cada integração ausente; MUST falhar ao iniciar somente se faltar banco, Redis ou segredo de sessão.

#### Scenario: Sem chave do Gemini
- **WHEN** a API inicia sem `GEMINI_API_KEY`
- **THEN** ela sobe normalmente e o log informa que a captura por IA está desabilitada e qual variável configurar

#### Scenario: Sem segredo de sessão
- **WHEN** a API inicia sem o segredo de sessão configurado
- **THEN** ela encerra com mensagem indicando a variável que falta

### Requirement: Estado das integrações consultável
`GET /api/health` MUST responder sem autenticação com o estado de banco, Redis, IA e OAuth, cada um como `ok`, `missing_config` ou `error`, sem expor valores de segredos.

#### Scenario: IA sem chave
- **WHEN** `GEMINI_API_KEY` não está configurada
- **THEN** `GET /api/health` mostra `ai: missing_config` e status geral `degraded`

#### Scenario: Tudo configurado
- **WHEN** todas as dependências estão disponíveis e configuradas
- **THEN** o status geral é `ok`

### Requirement: Erros padronizados de configuração
Operações que dependem de uma integração ausente MUST responder 503 com corpo `{ "error": { "code", "message" } }`, código `AI_NOT_CONFIGURED` ou `OAUTH_NOT_CONFIGURED` e mensagem em PT-BR que nomeia as variáveis de ambiente necessárias.

#### Scenario: Login Google sem credenciais
- **WHEN** `GOOGLE_CLIENT_ID` ou `GOOGLE_CLIENT_SECRET` não está configurado e o usuário inicia o login com Google
- **THEN** o sistema responde 503 com código `OAUTH_NOT_CONFIGURED` e a tela de login mostra a mensagem, mantendo o login dev disponível se habilitado

#### Scenario: Chave do Gemini rejeitada
- **WHEN** a chave existe mas a API do Gemini a recusa como inválida
- **THEN** a entrada bruta fica `FAILED` com mensagem indicando chave inválida, sem novas tentativas, e `GET /api/health` mostra `ai: error`
