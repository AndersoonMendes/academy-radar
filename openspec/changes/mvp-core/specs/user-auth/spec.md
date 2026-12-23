# Spec Delta

## Purpose

Identifica o estudante no Radar Acadêmico, via Google OAuth2 (com acesso de leitura ao Classroom) ou via modo de desenvolvimento local, e mantém a sessão e as credenciais do Google protegidas.

## ADDED Requirements

### Requirement: Login com Google OAuth2
O sistema MUST permitir login com conta Google, solicitando os escopos de identidade (`openid`, `email`, `profile`) e os escopos de leitura do Classroom `classroom.courses.readonly`, `classroom.coursework.me.readonly`, `classroom.announcements.readonly` e `classroom.courseworkmaterials.readonly`, com acesso offline para obter um refresh token.

#### Scenario: Primeiro login cria o usuário
- **WHEN** um estudante sem conta conclui o consentimento do Google
- **THEN** o sistema cria um registro em `users` com o e-mail e o nome do Google, `plan_tier = FREE`, guarda o token do Google e abre uma sessão autenticada

#### Scenario: Login de usuário existente
- **WHEN** um estudante cujo e-mail já existe conclui o consentimento do Google
- **THEN** o sistema não cria outro usuário, atualiza o token guardado e abre uma sessão para o usuário existente

#### Scenario: Consentimento negado ou state inválido
- **WHEN** o callback do Google chega com erro, sem código ou com parâmetro `state` que não confere com o emitido
- **THEN** o sistema não cria sessão e redireciona para a tela de login com uma mensagem de erro em PT-BR

### Requirement: Token do Google guardado de forma protegida
O sistema MUST guardar o token OAuth do Google cifrado em repouso e MUST NOT devolvê-lo em nenhuma resposta da API nem registrá-lo em logs.

#### Scenario: Leitura direta do banco
- **WHEN** alguém lê a coluna `google_oauth_token` diretamente no banco
- **THEN** o valor é um texto cifrado, ilegível sem a chave de cifragem configurada no servidor

#### Scenario: Perfil do usuário não expõe token
- **WHEN** o usuário autenticado consulta `GET /api/auth/me`
- **THEN** a resposta traz `id`, `email`, `full_name`, `plan_tier` e um indicador booleano `classroom_connected`, sem nenhum campo de token

### Requirement: Modo de login de desenvolvimento
O sistema MUST oferecer um login simplificado por e-mail, sem Google, apenas quando o modo dev estiver habilitado na configuração; com o modo desabilitado, o endpoint MUST se comportar como inexistente.

#### Scenario: Login dev habilitado
- **WHEN** o modo dev está habilitado e o cliente envia `POST /api/auth/dev-login` com um e-mail válido
- **THEN** o sistema cria o usuário se ele não existir (sem token do Google) e abre uma sessão autenticada

#### Scenario: Login dev desabilitado
- **WHEN** o modo dev está desabilitado e o cliente chama `POST /api/auth/dev-login`
- **THEN** o sistema responde 404 e não cria sessão

#### Scenario: Interface descobre os métodos de login
- **WHEN** um cliente sem sessão chama `GET /api/auth/config`
- **THEN** a resposta informa `google_enabled` (credenciais OAuth configuradas) e `dev_login_enabled`, sem expor segredos

### Requirement: Sessão autenticada obrigatória
O sistema MUST exigir sessão válida em todos os endpoints `/api/*`, exceto os de login, callback, configuração de login e verificação de saúde, e MUST permitir encerrar a sessão.

#### Scenario: Requisição sem sessão
- **WHEN** um cliente sem sessão válida chama `GET /api/items`
- **THEN** o sistema responde 401 com código de erro `UNAUTHENTICATED`

#### Scenario: Logout
- **WHEN** o usuário autenticado chama `POST /api/auth/logout`
- **THEN** a sessão é invalidada no cliente e requisições seguintes com ela recebem 401

### Requirement: Renovação do acesso ao Google
O sistema MUST renovar o access token do Google com o refresh token guardado quando ele expirar, e MUST sinalizar que o Classroom precisa ser reconectado quando a renovação falhar.

#### Scenario: Token expirado renovado
- **WHEN** uma operação que usa o Classroom encontra o access token expirado e o refresh token é válido
- **THEN** o sistema obtém um novo access token, atualiza o valor cifrado e conclui a operação

#### Scenario: Refresh token revogado
- **WHEN** o Google recusa o refresh token
- **THEN** a operação falha com código `CLASSROOM_RECONNECT_REQUIRED` e `GET /api/auth/me` passa a indicar `classroom_connected = false`
