# Proposal

## Why

Estudantes universitários perdem prazos de provas, listas e entregas porque essas informações chegam espalhadas: atividades formais e avisos soltos no mural do Google Classroom, mensagens encaminhadas em grupos de WhatsApp, prints de quadro e PDFs de cronograma. Hoje não existe um lugar único que leia essas fontes, entenda o que é prazo e o que é ruído, e mostre "o que vence esta semana". O **Radar Acadêmico** resolve isso com uma ingestão automática assistida por IA. O MVP Core é a primeira entrega de ponta a ponta: o repositório ainda não tem código.

## What Changes

- Criação do repositório do zero: `backend/` (FastAPI, Python 3.12), `frontend/` (Next.js App Router + PWA), `docker-compose.yml` (PostgreSQL 16 + `pgvector`, Redis 7) e `.env.example`.
- Modelo de dados com 7 tabelas (`users`, `courses`, `enrollments`, `raw_ingests`, `academic_items`, `attachments`, `user_item_states`), chaves UUID e coluna vetorial de 768 dimensões para deduplicação semântica.
- Login com Google OAuth2 (escopos de leitura do Classroom) e um modo de login de desenvolvimento para testes locais sem aprovação pública do Google.
- Gestão de disciplinas: importação do Classroom, criação manual, código de convite curto para colegas entrarem na mesma turma, cor por disciplina.
- Sincronização com o Classroom (`courseWork`, `announcements`, `courseWorkMaterials`), idempotente, guardando links do Drive sem baixar os arquivos.
- "Inbox Mágica": captura de texto solto (WhatsApp), imagem (print) ou PDF, processada em segundo plano.
- Parser com Gemini (`gemini-3.5-flash-lite` com saída estruturada): identifica a disciplina, classifica, infere datas relativas no fuso `America/Manaus` e descarta mensagens irrelevantes.
- Deduplicação semântica com embeddings + `pgvector`: um item novo muito parecido com outro recente da mesma disciplina é mesclado ao card existente em vez de duplicado.
- API REST para painel, itens (filtros, Kanban, confirmação de data inferida) e biblioteca de materiais.
- Interface web responsiva em PT-BR com Radar Urgente, Quadro Kanban, Biblioteca de PDFs e botão global "Nova Captura", instalável como PWA e capaz de receber compartilhamentos do celular (Web Share Target).
- Erros claros quando `GEMINI_API_KEY` ou as credenciais OAuth não estão configuradas.

**Fora do escopo do MVP:** integração direta com a API do WhatsApp (o número em `whatsapp_phone` só fica reservado), cobrança e diferenças funcionais entre `FREE` e `PRO`, notificações push, sincronização automática agendada do Classroom, download ou OCR dos arquivos do Drive, apps nativos e deploy em produção.

## Capabilities

### New Capabilities
- `user-auth`: login com Google OAuth2 e modo dev, sessão do usuário e guarda protegida do token do Google.
- `course-management`: disciplinas do usuário (importadas do Classroom ou criadas à mão), matrícula, papéis, cor e entrada na turma por código de convite.
- `classroom-sync`: leitura idempotente de atividades, avisos do mural e materiais do Classroom, transformando-os em itens e anexos.
- `capture-ingestion`: recebimento de capturas manuais (texto, imagem, PDF, compartilhamento do celular), registro bruto e processamento assíncrono com status consultável.
- `ai-item-extraction`: interpretação de conteúdo bruto pela IA: disciplina, categoria, título, resumo, prazo (explícito ou inferido) e descarte de ruído.
- `item-deduplication`: detecção de itens semanticamente equivalentes na mesma disciplina e mesclagem em vez de duplicação.
- `academic-board`: painel de urgência, listagem filtrada de itens, estado Kanban por usuário e confirmação de datas inferidas.
- `materials-library`: biblioteca de PDFs, slides, imagens e links agrupada por disciplina.
- `web-app`: interface web responsiva em PT-BR (barra com Nova Captura, Radar Urgente, Kanban, Biblioteca) instalável como PWA com Web Share Target.
- `service-configuration`: ambiente local reproduzível e comportamento explícito quando chaves de IA ou credenciais OAuth faltam.

### Modified Capabilities
- (nenhuma: não há specs existentes)

## Impact

- **Código:** todo novo, em `backend/`, `frontend/` e arquivos de infraestrutura na raiz.
- **APIs:** `/api/auth/*`, `/api/courses/*`, `/api/sync/classroom`, `/api/ingest/*`, `/api/dashboard`, `/api/items/*`, `/api/materials`.
- **Dependências externas:** Google OAuth2 + Google Classroom API (só leitura), Google Gemini API (`google-genai`), PostgreSQL 16 com `pgvector`, Redis 7.
- **Dados sensíveis:** tokens OAuth guardados cifrados; conteúdo de mensagens de turma enviado à API do Gemini.
- **Custo e cota:** chamadas ao Gemini por captura e por item sincronizado; o MVP assume uso individual ou de turma pequena dentro da cota da chave configurada.
