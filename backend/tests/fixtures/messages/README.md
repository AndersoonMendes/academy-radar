# Corpus de mensagens de turma

Cada caso é um par `NN_nome.txt` (conteúdo) + `NN_nome.expected.json` (resultado esperado).
Os textos imitam mensagens reais de grupos de turma e avisos de mural, **anonimizados**
(sem nomes reais, telefones ou e-mails). Adicione casos reais seguindo o mesmo formato.

Referência de tempo de todos os casos: **segunda-feira, 07/12/2026 10:30 (America/Manaus)**.
Disciplinas disponíveis: ver `courses.json`.

Campos do `.expected.json`:
- `source`: `WHATSAPP` | `MANUAL_TEXT` | `CLASSROOM_ANNOUNCEMENT` | `PDF_UPLOAD`
- `render` (opcional): `pdf` (PDF com texto), `scanned_pdf` (PDF só com imagem) ou `image` (PNG);
  o teste gera o binário a partir do `.txt`.
- `relevant`: se deve gerar itens.
- `items`: lista com `category`, `course` (nome exato de `courses.json` ou `null` → "Geral"),
  `due_local` (`YYYY-MM-DD`, `YYYY-MM-DDTHH:MM`, `null` ou `"any"`), `title_contains` (opcional)
  e `links` (opcional).
