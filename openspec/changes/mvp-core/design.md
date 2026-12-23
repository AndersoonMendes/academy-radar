# Design

## Context

O repositório está vazio (só `openspec/`). Motivação e escopo em `proposal.md`; comportamento exigido em `specs/`. Restrições que moldam a solução:

- Stack fixada pelo pedido: FastAPI + SQLAlchemy 2.0 async (`asyncpg`) + Alembic + Pydantic v2; Next.js App Router + TypeScript + Tailwind + Lucide; PostgreSQL 16 com `pgvector`; Redis 7; SDK `google-genai`.
- Desenvolvimento local em WSL/Ubuntu, com infraestrutura via Docker Compose.
- Fuso único `America/Manaus` (UTC-4, sem horário de verão) e interface PT-BR.
- Os escopos do Classroom são "sensíveis" para o Google: até a verificação do app, só contas cadastradas como usuários de teste na tela de consentimento conseguem logar. Por isso existe o modo dev.

## Goals / Non-Goals

**Goals:**
- Um fluxo completo e testável localmente: login → disciplinas → captura ou sync → item no Radar/Kanban/Biblioteca.
- Pipeline de ingestão determinístico ao redor da IA: a IA só propõe, o código valida, resolve fuso, deduplica e grava.
- Testes do parser sem rede (cliente Gemini substituível), com testes "live" opcionais.

**Non-Goals:**
- Deploy, observabilidade de produção, multi-região.
- Sincronização agendada ou por webhook do Classroom, e propagação de edições feitas no Classroom depois da primeira leitura.
- OCR próprio ou download de arquivos do Drive.
- Regras de plano `FREE`/`PRO` (a coluna existe, sem efeito).

## Decisions

### D1. Layout do repositório
```
backend/   app/{api,core,db,models,schemas,services,ai,workers}/, alembic/, tests/
frontend/  src/app/, src/components/, src/lib/, public/
docker/    postgres/init/01-extensions.sql
docker-compose.yml  .env.example  README.md
```
O Compose sobe só `db` (`pgvector/pgvector:pg16`) e `redis` (`redis:7-alpine`), com volumes nomeados e healthchecks. API, worker e Next rodam no host com hot reload (`uv run uvicorn`, `uv run arq`, `npm run dev`). Gerenciador Python: `uv` com `pyproject.toml`. **Alternativa:** conteinerizar tudo; recusada para o MVP porque o hot reload sobre `\\wsl.localhost` fica lento e mais frágil.

### D2. ARQ em vez de `BackgroundTasks`
Ingestões e sync rodam como jobs ARQ em um processo worker separado. **Por quê:** o Redis já está na stack; ARQ dá novas tentativas, timeout por job, sobrevive a restart da API e não disputa o event loop do Uvicorn com chamadas longas ao Gemini e ao PyMuPDF. `BackgroundTasks` perderia jobs em restart e não tem retry. Jobs: `process_ingest(ingest_id)` (máx. 3 tentativas, backoff exponencial) e `sync_classroom(user_id, sync_id)`. O estado do sync fica em hash Redis `sync:{id}` (TTL 24 h); não há tabela para isso.

### D3. Sessão e autenticação
- JWT HS256 assinado com `SESSION_SECRET`, em cookie `ra_session` `HttpOnly`, `SameSite=Lax`, `Secure` fora de localhost, validade de 14 dias. Logout apaga o cookie (não há lista de revogação no MVP).
- O Next faz `rewrites` de `/api/*` para a API, então navegador, cookie e API ficam na mesma origem: sem CORS nem cookie de terceiros.
- OAuth feito pela API (`GET /api/auth/google/login` → Google → `GET /api/auth/google/callback`) com `httpx` puro: `access_type=offline`, `prompt=consent` (garante refresh token), `state` aleatório em cookie assinado de curta duração.
- Token do Google guardado como JSON (`access_token`, `refresh_token`, `expiry`, `scopes`) cifrado com **Fernet** (`cryptography`), chave em `TOKEN_ENCRYPTION_KEY`. Coluna `google_oauth_token` é `TEXT` com o texto cifrado. **Alternativa:** `pgcrypto`; recusada porque a chave transitaria em SQL e apareceria em logs de query.
- Modo dev: `AUTH_DEV_MODE=true` registra o roteador `/api/auth/dev-login`; com `false` a rota nem existe (404 natural).
- Dependência FastAPI `current_user` em todos os roteadores, exceto auth e health.

### D4. Acesso ao Classroom via REST com `httpx`
Chamadas diretas a `https://classroom.googleapis.com/v1/...` com `httpx.AsyncClient`, paginação por `pageToken`, em vez de `google-api-python-client` (síncrono, pesado, discovery em tempo de execução). Endpoints: `courses?studentId=me&courseStates=ACTIVE`, `courses/{id}/courseWork?courseWorkStates=PUBLISHED`, `courses/{id}/announcements`, `courses/{id}/courseWorkMaterials`. `dueDate`/`dueTime` do Classroom estão em **UTC** e são convertidos como tal (sem `dueTime`: 23:59 de Manaus do dia informado). Renovação de token em um wrapper que tenta uma vez em 401 e grava o token novo.

Mapeamento por fonte:
| Fonte | IA | Item |
|---|---|---|
| `courseWork` | só categoria + resumo (modo `classify`) | título/prazo oficiais, `is_verified=true` |
| `announcements` | parser completo, disciplina fixa | 0..n itens ou `IGNORED` |
| `courseWorkMaterials` | nenhuma | 1 item `MATERIAL` com anexos; entrada bruta `CLASSROOM_WORK` com `external_id = "material:<id>"` (mantém o enum de origens pedido) |

Anexos: `driveFile` → `GOOGLE_DRIVE` (tipo deduzido de `title`/mime: `.pdf`→PDF; Slides/`.ppt(x)`→SLIDE; imagem→IMAGE; demais→LINK), `link`/`youtubeVideo`/`form` → `EXTERNAL_URL` + `LINK`.

### D5. Modelo de dados
As 7 tabelas pedidas, com UUID v4 (`gen_random_uuid()`), enums como tipos `ENUM` do PostgreSQL e `timestamptz` em UTC. Colunas e restrições **adicionadas** ao pedido, por necessidade das specs:

| Tabela | Acréscimo | Motivo |
|---|---|---|
| `courses` | `owner_user_id` (FK nullable) | marca a disciplina pessoal "Geral" (não aceita convite) |
| `enrollments` | PK `(user_id, course_id)`, `created_at` | matrícula única |
| `raw_ingests` | `course_hint_id`, `file_path`, `file_mime`, `file_name`, `error_message`, `result` (JSONB: itens `created`/`merged`, motivo de descarte), `processed_at` | status consultável e reprocessamento |
| `academic_items` | `updated_at`; índice HNSW `embedding vector_cosine_ops`; índice `(course_id, created_at)` | dedup e listagem |
| `attachments` | `created_at`, `mime_type`, `storage_path` (arquivo local de `LOCAL_UPLOAD`); único `(item_id, url)` | biblioteca e mesclagem sem repetir |
| `user_item_states` | PK `(user_id, item_id)` | estado único por usuário |

`UNIQUE (source_type, external_id)` em `raw_ingests`: como o PostgreSQL trata `NULL` como distinto, capturas manuais (`external_id` nulo) nunca colidem. Itens são da **disciplina**, não do usuário; visibilidade = matrícula. O estado Kanban é criado só quando o usuário age (LEFT JOIN + `COALESCE(kanban_status,'INBOX')`). `academic_items.course_id` é `NOT NULL`: quando a IA não identifica disciplina, usa-se a "Geral" do usuário (D7).

Extensões `vector` e `unaccent` criadas no init script do Compose **e** na primeira migração (`CREATE EXTENSION IF NOT EXISTS`), para que o banco de teste também as tenha. Código de convite: 6 caracteres do alfabeto `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, gerado com `secrets` e retentado em colisão de índice único.

### D6. Parser de IA (`backend/app/ai/ai_parser.py`)
- Cliente fino `GeminiGateway` (protocolo) com `generate_structured(...)` e `embed(...)`; implementação real com `google-genai` e implementação falsa para testes. Criado sob demanda: sem `GEMINI_API_KEY`, `get_ai_gateway()` levanta `AINotConfigured` → 503.
- Modelo `gemini-3.5-flash-lite` (configurável por `GEMINI_MODEL`). A proposta original fixava `gemini-2.5-flash`, mas em 17/12/2026 o Google passou a responder 404 "no longer available to new users" para esse modelo e sugeriu o `gemini-3.5-flash-lite`. Ele tem nível gratuito, respondeu em ~1 s com saída estruturada e resolveu corretamente a data relativa do teste. `temperature=0`, `response_mime_type="application/json"`, `response_schema` = schema Pydantic:
  ```
  ParsedCapture { is_relevant: bool, ignore_reason: str|None, items: list[ParsedItem] }
  ParsedItem    { title: str(≤120), summary: str(≤280), category: Literal[EXAM..ANNOUNCEMENT],
                  course_ref: str|None, due_local: str|None  # "YYYY-MM-DD" ou "YYYY-MM-DDTHH:MM"
                  date_evidence: str|None, links: list[str] }
  ```
  A resposta é revalidada com `ParsedCapture.model_validate_json`; falha de validação = falha da tentativa.
- **Datas:** a IA devolve data/hora **local, sem fuso**; o código aplica `ZoneInfo("America/Manaus")`, 23:59 quando não há hora, e converte para UTC. Fuso nunca fica a cargo do modelo. O prompt traz "agora" (`segunda-feira, 07/12/2026 10:30, America/Manaus`) e as regras (próxima ocorrência futura; "semana que vem" = semana seguinte; data sem ano = próxima ocorrência). Qualquer `due_local` vindo do parser gera `is_date_inferred=true`, `is_verified=false`.
- **Disciplina:** o prompt lista as matrículas como `{ref: "c1", nome, código, período}` (refs curtas, não UUIDs, para reduzir erro de cópia); `course_ref` fora da lista é tratado como nulo. Prioridade: `course_hint_id` > disciplina de origem (Classroom) > `course_ref` > "Geral".
- **Entrada multimodal:** imagem → `Part.from_bytes(mime)`; PDF com texto → texto do PyMuPDF (até ~100 mil caracteres, marcando páginas); PDF sem texto (menos de 50 caracteres no total) → `Part.from_bytes(application/pdf)`.
- **Links:** regex de URLs no texto original unida a `links` da IA; deduplicada; tipo deduzido pela URL.
- **Embeddings:** `gemini-embedding-001` com `output_dimensionality=768` e `task_type="SEMANTIC_SIMILARITY"`, normalizado L2 no código (dimensões truncadas não vêm normalizadas). Texto embutido: `"{categoria} | {disciplina} | {título} | {resumo}"`. **Alternativa:** `text-embedding-004` (768 nativo); recusado por ser o modelo legado, em desativação.
- **Erros:** 429/5xx/timeout → retry (tenacity no gateway, depois retry do ARQ). Chave inválida (400/403 `API_KEY_INVALID`/`PERMISSION_DENIED`) → `FAILED` imediato, sem retry, e flag `health:ai_error` no Redis por 10 min.

### D7. Pipeline de processamento (`services/ingest_pipeline.py`)
```
raw_ingest PENDING
  └─ carrega conteúdo (texto | imagem | PDF→texto) e matrículas do usuário
  └─ parser IA → ParsedCapture (validado)
       ├─ !is_relevant ou items=[] → IGNORED (result.reason)
       └─ para cada item: resolve disciplina, data (UTC), links
            └─ embed (em lote)
            └─ transação por disciplina:
                 pg_advisory_xact_lock(hash(course_id))
                 busca candidatos: course_id = X AND created_at >= now()-7d
                                   AND id NOT IN (lote atual)
                                   ORDER BY embedding <=> v LIMIT 5
                 primeiro candidato com sim = 1 - distância > DEDUP_THRESHOLD (0.90)
                 que as travas não vetem (identificador do título diferente, ex. Lista 3 × 4
                 ou P1 × P2; prazos a mais de 1 dia). Motivo: com embeddings reais, itens
                 irmãos dão 0,94–0,95, o mesmo que um duplicado verdadeiro (17/12/2026).
                   ├─ sim → merge (anexos novos, regra de prazo) → "merged"
                   └─ não → insert item + anexos (+ upload como LOCAL_UPLOAD) → "created"
  └─ PROCESSED (result.items) | FAILED (error_message)
```
O lock consultivo por disciplina impede que dois workers criem o mesmo item em paralelo (ex.: dois colegas colando a mesma mensagem). Regra de prazo na mesclagem conforme a spec `item-deduplication`. Itens de `courseWork` também passam pela dedup, o que permite "promover" um card inferido vindo do WhatsApp para o prazo oficial.

### D8. Uploads
Arquivos em `UPLOAD_DIR` (padrão `./data/uploads`, fora do git) como `{uuid}.{ext}`, gravados na requisição antes do enfileiramento. Servidos por `GET /api/files/{attachment_id}`, que confere matrícula na disciplina do item (404 caso contrário). Limites (15 MB, 50 páginas, tipos) validados na API; o tamanho é lido em streaming para não carregar o arquivo inteiro antes de recusar. Detecção de WhatsApp: regex de cabeçalho `^\[?\d{1,2}/\d{1,2}/\d{2,4},? \d{1,2}:\d{2}` em alguma linha, ou origem Web Share.

### D9. API e erros
Roteadores: `auth`, `courses`, `sync`, `ingest`, `items`, `dashboard`, `materials`, `files`, `health`. Envelope único de erro `{"error": {"code": "...", "message": "PT-BR"}}` via exception handlers (incluindo 422 do Pydantic, com mensagens traduzidas). Códigos: `UNAUTHENTICATED`, `NOT_FOUND`, `INVITE_NOT_FOUND`, `AI_NOT_CONFIGURED`, `OAUTH_NOT_CONFIGURED`, `CLASSROOM_NOT_CONNECTED`, `CLASSROOM_RECONNECT_REQUIRED`, `FILE_TOO_LARGE`, `UNSUPPORTED_MEDIA`, `INVALID_STATE`. Datas na API em ISO 8601 com offset `-04:00`. Painel: janelas calculadas em Python com `ZoneInfo` e passadas como limites UTC para o SQL. Busca da biblioteca: `unaccent(lower(...)) LIKE unaccent(lower(:q))`.

### D10. Configuração (`pydantic-settings`)
Obrigatórias (falha no boot): `DATABASE_URL`, `REDIS_URL`, `SESSION_SECRET`. Opcionais por integração: IA = `GEMINI_API_KEY` (+ `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL`); OAuth = `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` + `GOOGLE_REDIRECT_URI` + `TOKEN_ENCRYPTION_KEY` (todas ou nenhuma conta como configurado). Outras: `AUTH_DEV_MODE`, `APP_TIMEZONE` (padrão `America/Manaus`), `UPLOAD_DIR`, `DEDUP_THRESHOLD`, `DEDUP_WINDOW_DAYS`, `FRONTEND_URL`. No boot, um aviso em PT-BR por integração ausente.

### D11. Front-end
- Next.js 15 (App Router) + TypeScript estrito + Tailwind + `lucide-react`. **TanStack Query** para dados, cache e polling do status de captura e sync (1,5 s até estado final). **dnd-kit** para o Kanban (acessível, funciona com toque); no celular, menu "Mover para…".
- Rotas: `/login`, `/` (Radar | Kanban | Biblioteca), `/disciplinas`. `middleware.ts` redireciona para `/login` sem cookie; a validade real é checada pela API (401 → login).
- Datas: utilitário único `formatManaus()` com `Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Manaus' })` e rótulos relativos ("hoje", "amanhã", "atrasado").
- Cores: a disciplina usa `color_hex` da matrícula como faixa lateral do card e cabeçalho do grupo na biblioteca; paleta fixa de 10 cores com contraste AA sobre branco.
- **PWA:** `app/manifest.ts` + **Serwist** (`@serwist/next`) para o service worker (precache da casca, página offline). **Web Share Target** com `share_target` `POST` `multipart/form-data` para `/share-target`; o **service worker** intercepta esse POST, guarda texto/arquivos no IndexedDB e redireciona para `/?share=pending`; a página abre o painel de Nova Captura preenchido. Guardar no IndexedDB faz o conteúdo sobreviver ao redirecionamento para login. **Alternativa:** route handler do Next recebendo o POST; recusada porque não consegue passar o arquivo ao painel do cliente sem subir para o servidor antes da confirmação do usuário.

### D12. Estratégia de testes
- Backend: `pytest` + `pytest-asyncio` + `httpx.AsyncClient` (ASGI). Banco de teste `radar_test` no mesmo Postgres do Compose, migrado com Alembic uma vez por sessão; transação com rollback por teste.
- Parser: `FakeGeminiGateway` com respostas gravadas. Corpus em `backend/tests/fixtures/messages/` com mensagens reais de turma **anonimizadas** (nomes, telefones) e o resultado esperado (`*.expected.json`). Relógio congelado (`time-machine`) em 07/12/2026 10:30 Manaus para as datas relativas. Testes `@pytest.mark.live` chamam o Gemini de verdade e só rodam com `GEMINI_API_KEY` e `-m live`.
- Dedup: vetores sintéticos controlados (similaridade exata conhecida) contra o `pgvector` real.
- Classroom: respostas HTTP simuladas com `respx`.
- Front: Vitest + Testing Library para utilitários de data e componentes principais; verificação manual do PWA e do share target em Android (Chrome).

## Risks / Trade-offs

- [O Gemini erra a data relativa ou a disciplina] → o fuso é resolvido em código; toda data vinda de texto fica marcada como inferida e vai para "aguardando confirmação"; a correção é de um clique.
- [Falso positivo na dedup (P1 × P2 da mesma disciplina, ambos recentes)] → limiar alto (0,90) e configurável, categoria e título no texto embutido, itens do mesmo lote nunca se mesclam; a mesclagem nunca apaga dados (só acrescenta anexos). Calibrar o limiar com o corpus de testes.
- [Falso negativo na dedup (mesmo aviso com redação muito diferente)] → aceitável no MVP: gera um card duplicado que o usuário arquiva.
- [Edições no Classroom após a primeira leitura não são refletidas] → idempotência por `(source_type, external_id)` ignora registros já lidos; registrado como non-goal. Evolução: comparar `updateTime`.
- [Cota e custo do Gemini em sync de muitas turmas] → `courseWorkMaterials` não usa IA; `courseWork` usa só classificação; embeddings em lote; concorrência do worker limitada (`max_jobs=4`).
- [Verificação do app Google pendente bloqueia logins reais] → usuários de teste na tela de consentimento + modo dev.
- [Mensagens de turma enviadas a um provedor externo] → documentar no README; o MVP não envia telefones nem nomes de usuários no prompt, só o conteúdo colado e os nomes das disciplinas.
- [Uploads locais não escalam nem têm backup] → aceitável localmente; `storage_provider` permite trocar por armazenamento de objetos depois.
- [Qualquer matriculado pode corrigir a data para toda a turma] → simples e útil em turma pequena; papel `CURATOR` fica reservado para moderação futura.
- [Sessão JWT sem revogação no servidor] → validade de 14 dias; aceitável no MVP.

## Migration Plan

Projeto novo, sem dados existentes. Subida local: `docker compose up -d` → `uv run alembic upgrade head` → `uv run uvicorn app.main:create_app --factory` + `uv run arq app.workers.WorkerSettings` (seed opcional: `uv run python -m app.scripts.seed`) → `npm run dev`. Rollback de schema por `alembic downgrade`.

## Open Questions

- Nome do projeto no Google Cloud e quem serão os usuários de teste da tela de consentimento (necessário só para o login Google real; não muda código).
- Ícones definitivos do PWA (o MVP usa ícones provisórios gerados a partir do logotipo em texto).
