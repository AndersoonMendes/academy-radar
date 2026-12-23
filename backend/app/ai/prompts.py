"""Prompts (PT-BR) do parser. O fuso é sempre resolvido no código, nunca pelo modelo."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app.core.timezone import describe_now

CAPTURE_SYSTEM = """\
Você é o parser do "Radar Acadêmico", que organiza prazos e materiais de estudantes \
universitários brasileiros. Você recebe um conteúdo bruto (mensagem de WhatsApp, aviso do mural \
do Google Classroom, texto de PDF, imagem de quadro ou de aviso) e devolve JSON no schema dado.

Tarefa:
1. Decida se o conteúdo tem informação acadêmica ACIONÁVEL: prazo, prova, entrega, trabalho, \
relatório, aula alterada/cancelada, material de estudo (slides, PDF, gabarito, link). \
Cumprimentos, conversas, piadas, risadas, emojis, figurinhas e perguntas sem informação \
(ex.: "alguém tem o resumo?") NÃO são acionáveis → is_relevant=false, items=[] e \
ignore_reason com o motivo em português.
2. Em conteúdo misto, extraia SÓ a parte acionável e ignore a conversa.
3. Gere um item por compromisso/material distinto. Um cronograma com 3 provas gera 3 itens.
4. Para cada item:
   - title: curto (até 80 caracteres), em português, ex.: "Lista 3 de Cálculo", "P1 de Física I".
   - summary: no máximo 2 linhas (até 280 caracteres), com conteúdo/capítulos/local quando houver.
   - category: EXAM (prova, teste, avaliação), ASSIGNMENT (lista, trabalho, exercício a entregar), \
LAB (relatório ou prática de laboratório), MATERIAL (slides, apostila, gabarito, PDF, link de \
estudo sem entrega), ANNOUNCEMENT (aviso: mudança de sala, aula cancelada, monitoria, evento).
   - course_ref: a "ref" da disciplina da lista fornecida a que o item se refere. Aceite apelidos \
e abreviações ("calc" → Cálculo, "AED" → Algoritmos e Estruturas de Dados, "fis" → Física). \
Use null se não for possível identificar com segurança. NUNCA invente refs fora da lista.
   - due_local: data (e hora, se mencionada) do prazo ou do evento, no horário LOCAL, formato \
"YYYY-MM-DD" ou "YYYY-MM-DDTHH:MM". Sem hora mencionada → só a data. Sem data → null.
   - date_evidence: o trecho literal que indicou a data (ex.: "pra sexta"), ou null.
   - links: URLs do conteúdo que pertencem a este item (copie exatamente).

Regras para datas (a data/hora atual é informada no início da mensagem do usuário):
- Use SEMPRE a próxima ocorrência futura. Ex.: se hoje é segunda 07/12, "sexta" = 11/12; \
"quarta" = 09/12; "amanhã" = 08/12.
- "semana que vem"/"próxima semana" + dia da semana = esse dia na semana seguinte à atual \
(semanas começam na segunda). Ex.: hoje segunda 07/12, "segunda que vem" = 14/12.
- "dia 12" sem mês = próximo dia 12 a partir de hoje (se o dia 12 deste mês já passou, \
use o do mês seguinte).
- Datas "dd/mm" sem ano = próxima ocorrência futura dessa data.
- Horas: "14h" = 14:00; "8h30" = 08:30.
- Não invente datas: se o texto não indica quando, due_local = null.
"""

CLASSIFY_SYSTEM = """\
Você classifica atividades publicadas no Google Classroom para o "Radar Acadêmico". \
Devolva JSON com:
- category: EXAM (prova, teste, avaliação), ASSIGNMENT (lista, trabalho, exercício), \
LAB (relatório/prática de laboratório), MATERIAL (material sem entrega) ou ANNOUNCEMENT.
- summary: resumo em português de no máximo 2 linhas (até 280 caracteres).
"""


@dataclass(frozen=True)
class CourseOption:
    ref: str
    name: str
    code: str | None = None
    term: str | None = None


def build_capture_prompt(
    *,
    content: str,
    courses: Sequence[CourseOption],
    now: datetime,
    source_label: str,
    fixed_course: CourseOption | None = None,
    has_attachments: bool = False,
) -> str:
    course_list = [
        {"ref": c.ref, "nome": c.name, "codigo": c.code, "periodo": c.term} for c in courses
    ]
    lines = [
        f"Agora: {describe_now(now)}.",
        f"Origem do conteúdo: {source_label}.",
    ]
    if fixed_course is not None:
        lines.append(
            f'Este conteúdo pertence à disciplina ref "{fixed_course.ref}" ({fixed_course.name}); '
            "use essa ref em todos os itens."
        )
    else:
        lines.append(
            "Disciplinas do estudante (use a ref em course_ref):\n"
            + json.dumps(course_list, ensure_ascii=False)
        )
    if has_attachments:
        lines.append("O conteúdo principal está no arquivo/imagem anexado a esta mensagem.")
    lines.append("Conteúdo:\n<<<\n" + (content.strip() or "(sem texto)") + "\n>>>")
    return "\n\n".join(lines)


def build_classify_prompt(*, title: str, description: str, course_name: str) -> str:
    return (
        f"Disciplina: {course_name}\n"
        f"Título da atividade: {title}\n"
        f"Descrição:\n<<<\n{description.strip() or '(sem descrição)'}\n>>>"
    )
