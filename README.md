# Radar Acadêmico

Aplicação web/PWA que junta num só lugar os prazos, provas, listas de exercícios e materiais da
faculdade. Ela sincroniza o Google Classroom (atividades, avisos do mural e materiais) e recebe
capturas manuais: mensagens de WhatsApp coladas, PDFs e imagens. A IA (Google Gemini) transforma
cada captura em cards com disciplina, categoria e prazo. Datas relativas ("sexta que vem") são
resolvidas no fuso `America/Manaus`, e cards repetidos são mesclados por similaridade semântica
(pgvector).

Telas:

- **Radar Urgente:** prazos dos próximos 7 dias e datas inferidas para confirmar.
- **Kanban:** Inbox / A Fazer / Fazendo / Concluído.
- **Biblioteca:** materiais agrupados por disciplina.

| Camada | Tecnologias |
|---|---|
| Infra | Docker Compose: PostgreSQL 16 + pgvector, Redis 7 |
| API | Python 3.12, FastAPI, SQLAlchemy 2 async (asyncpg), Alembic, Pydantic v2 |
| Jobs | ARQ (Redis): processamento de capturas e sincronização do Classroom |
| IA | `google-genai`: `gemini-3.5-flash-lite` (saída estruturada) e `gemini-embedding-001` (768 dimensões) |
| Web | Next.js 15 (App Router), TypeScript, Tailwind 4, TanStack Query, dnd-kit, Serwist (PWA) |

A especificação completa (requisitos, decisões e tarefas) está em
[`openspec/changes/mvp-core/`](openspec/changes/mvp-core/).

## Pré-requisitos

- Docker (Docker Desktop no Windows/macOS)
- [uv](https://docs.astral.sh/uv/), que instala o Python 3.12 automaticamente
- Node.js 20 ou mais recente, com npm

## Subida local, passo a passo

Rode os comandos a partir da raiz do repositório.

1. **Configuração**

   ```bash
   git clone https://github.com/AndersoonMendes/academy-radar.git
   cd academy-radar
   cp .env.example .env
   ```

   Edite `.env` e troque o `SESSION_SECRET`. Cada variável está comentada no arquivo. Gemini e
   Google OAuth são opcionais: sem eles o app sobe em modo degradado (veja abaixo).

2. **Banco e Redis**

   ```bash
   docker compose up -d --build
   ```

   O Postgres usa uma imagem local (`docker/postgres/`) que já cria as extensões `vector` e
   `unaccent` e o banco de testes `radar_test`.

3. **API**, num terminal:

   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run python -m app.scripts.seed        # opcional: usuário dev@radar.local com 3 disciplinas e cards
   uv run uvicorn app.main:create_app --factory --reload --port 8000
   ```

   A documentação interativa da API fica em http://localhost:8000/docs.

4. **Worker** (processa capturas e sincronizações), noutro terminal:

   ```bash
   cd backend
   uv run arq app.workers.WorkerSettings
   ```

5. **Web**, noutro terminal:

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

   Abra http://localhost:3000. O Next encaminha `/api/*` para a API (`API_URL`, padrão
   `http://localhost:8000`), então navegador, cookie de sessão e API ficam na mesma origem.

Para conferir se está tudo de pé, acesse `GET http://localhost:8000/api/health`. Ele responde
`ok` ou `degraded` e lista o estado do banco, do Redis, da IA e do OAuth.

## Modo dev (login sem Google)

Com `AUTH_DEV_MODE=true`, a tela de login mostra o campo **Login de desenvolvimento**: basta um
e-mail, sem senha. Use `dev@radar.local` para entrar no usuário criado pelo seed. **Nunca habilite
isso em produção.**

## Integrações

### Google Gemini (captura por IA)

1. Gere uma chave em https://aistudio.google.com/apikey.
2. Preencha `GEMINI_API_KEY` no `.env`.
3. Reinicie a API e o worker.

Sem a chave, a API sobe com um aviso no log. Nesse caso `POST /api/ingest/manual` responde
`503 AI_NOT_CONFIGURED`, e o painel de captura explica em PT-BR o que falta. Na sincronização do
Classroom, atividades e materiais são importados mesmo assim, só que sem classificação nem
deduplicação por IA. Já os avisos do mural dependem da IA: sem a chave, a sincronização os conta
como falha, com a mensagem de IA não configurada.

### Google OAuth e Classroom

1. No [Google Cloud Console](https://console.cloud.google.com/), crie um projeto e habilite a
   **Google Classroom API**.
2. Em **Tela de consentimento OAuth**, deixe o app em modo *Testing* e adicione sua conta em
   **Usuários de teste**. Escopos usados: `classroom.courses.readonly`,
   `classroom.coursework.me.readonly`, `classroom.announcements.readonly` e
   `classroom.courseworkmaterials.readonly`, além de `openid`, `email` e `profile`.
3. Crie uma credencial **ID do cliente OAuth** do tipo *Aplicativo da Web*, com o URI de
   redirecionamento autorizado `http://localhost:3000/api/auth/google/callback`.
4. Preencha no `.env` as quatro variáveis: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
   `GOOGLE_REDIRECT_URI` e `TOKEN_ENCRYPTION_KEY`. Para gerar a última:

   ```bash
   cd backend && uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

5. Reinicie a API. Entre com Google e use **Disciplinas → Sincronizar Classroom**.

Se faltar alguma das quatro variáveis, o botão do Google fica desabilitado e
`/api/auth/google/login` responde `503 OAUTH_NOT_CONFIGURED` com a lista do que falta.

## Testes

```bash
cd backend
uv run pytest            # unitários e integração (usa o banco radar_test e o Redis db 15)
uv run ruff check .

cd ../frontend
npm run lint
npm test                 # Vitest; roda com TZ=America/Sao_Paulo para provar a exibição em Manaus
npm run build
```

### Testes com o Gemini real (`-m live`)

O corpus de mensagens em `backend/tests/fixtures/messages/` (sintético e anonimizado) também
roda contra a API real do Gemini:

```bash
cd backend
uv run pytest -m live -s
```

- Sem `GEMINI_API_KEY` no `.env`, os testes live são pulados. Eles nunca rodam na bateria
  padrão.
- A execução imprime a acurácia de categoria, disciplina e data, e falha abaixo de 80%.
- Também imprime as similaridades de cosseno entre pares duplicados e entre pares distintos.
  Use esses números para calibrar `DEDUP_THRESHOLD` (padrão `0.90`). O limiar ideal fica entre
  a menor similaridade dos duplicados e a maior dos distintos.
- Cada execução consome cota da sua chave.

### Resultado registrado (17/12/2026, `gemini-3.5-flash-lite`)

**Fluxo ponta a ponta** (Compose → migrações → seed → API + worker + Next em produção →
login dev, no Chrome a 1280 px):

| Passo | Resultado |
|---|---|
| Colar mensagem de WhatsApp "relatório do pêndulo 2 … amanhã até as 18h" (hoje = qui., 17/12) | Processada em 5,4 s. Criou 1 item "Relatório do Pêndulo 2", Física I, Laboratório, prazo **sex., 18/12, 18:00** |
| Radar Urgente | Card com rótulo "amanhã" e selo **Data inferida pela IA** |
| Confirmar | Selo some e a data passa a verificada |
| Mover no Kanban para Fazendo | Card continua em Fazendo depois de recarregar a página |
| Enviar PDF de cronograma de Cálculo I | Processado em 3,8 s. Criou 4 itens: Lista 5 (22/12 23:59), Lista 6 (05/01 23:59), P2 (08/01 08:00) e Slides da aula 18 (material com o link do Drive) |
| Biblioteca | Cálculo I mostra o `cronograma-calculo.pdf` e o link do Drive dos slides |

Todas as datas vindas de texto chegam marcadas como inferidas, inclusive as escritas por extenso
no PDF. É o comportamento especificado: o estudante confirma tudo o que a IA leu.

**Corpus** (`pytest -m live`, 18 casos): relevância 100%, disciplina 100%, data 100%,
categoria 94% (1 erro, no caso 18).

**Calibração da deduplicação:** duplicado real 0,940; itens distintos 0,949 (P1 × P2) e 0,940
(Lista 3 × Lista 4). Itens diferentes da mesma disciplina ficam tão próximos quanto duplicados
verdadeiros, então nenhum limiar de similaridade sozinho separa os dois casos. Por isso a
similaridade só aponta candidatos, e duas travas vetam a mesclagem:
- títulos com identificadores diferentes (Lista 3 × Lista 4, P1 × Prova 2, Aula 8 × Aula 9);
- prazos a mais de 1 dia de distância.

Conferido com o Gemini real: um "lembrete da lista 6" mesclou na Lista 6 já existente, e a
"P3" virou card novo em vez de sumir dentro da P2.

## PWA e compartilhamento pelo celular

O service worker só é gerado no build de produção (em dev ele atrapalharia o hot reload):

```bash
cd frontend && npm run build && npm start
```

- **Instalar:** pelo Chrome, menu → *Instalar app*. Sem rede, as telas mostram a página
  `/offline`. Os dados da API nunca são servidos do cache.
- **Compartilhar (Android):** depois de instalado, o Radar Acadêmico aparece na folha de
  compartilhamento do sistema.
  - Aceita texto (ex.: uma mensagem do WhatsApp), PDFs e imagens.
  - O conteúdo abre no painel **Nova Captura** já preenchido, e você revisa antes de enviar.
  - Se a sessão tiver expirado, o conteúdo fica guardado no aparelho e reaparece depois do
    login.
- **Testar no celular:** PWAs exigem HTTPS ou `localhost`. O caminho mais simples é conectar o
  aparelho por USB e usar `chrome://inspect` → *Port forwarding* (`3000 → localhost:3000`).
  Depois abra `http://localhost:3000` no Chrome do Android.

Para regenerar os ícones (`frontend/public/icons/`):

```bash
cd backend && uv run python ../scripts/generate_icons.py
```

## Privacidade

- Tudo roda localmente: banco, Redis e uploads (`data/uploads/`, fora do controle de versão).
- O texto das capturas, o conteúdo de PDFs e imagens e os avisos do Classroom são enviados à API
  do Google Gemini para extração. Não envie conteúdo que você não pode compartilhar com esse
  serviço.
- **Atenção ao nível gratuito do Gemini:** pelas condições do Google, o conteúdo enviado com uma
  chave gratuita pode ser usado para melhorar os produtos do Google. No nível pago, não é. Para
  mensagens de colegas e materiais da turma, prefira uma chave com faturamento ativo.
- O token do Google é guardado cifrado (Fernet, `TOKEN_ENCRYPTION_KEY`). O acesso ao Classroom é
  somente leitura, e arquivos do Drive não são baixados: só os links são guardados.
- A sessão usa um cookie `HttpOnly` assinado (`ra_session`).
- As mensagens de teste do repositório são sintéticas: não commite conversas reais de grupos.

## Solução de problemas

- **`ConfigError` ao iniciar a API:** falta uma variável obrigatória (`DATABASE_URL`,
  `REDIS_URL` ou `SESSION_SECRET`). A mensagem diz qual.
- **Docker Desktop com o projeto dentro do WSL:** o Compose não usa bind mounts, porque os
  scripts de init entram na imagem `docker/postgres/`. Se você mudar
  `docker/postgres/init/`, rode `docker compose build db` e recrie o volume
  (`docker compose down -v`).
- **Captura parada em "Processando…":** confira se o worker ARQ está rodando.
- **Erro 500 nas rotas `/api` com `npm start`:** o endereço da API (`API_URL`) é gravado no
  momento do `npm run build`. Se a API não estiver em `http://localhost:8000`, rode o build com a
  variável definida, por exemplo `API_URL=http://localhost:8001 npm run build`. Em `npm run dev`
  ela é lida a cada início.
