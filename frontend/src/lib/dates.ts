// Toda data é exibida no fuso de Manaus, independentemente do fuso do dispositivo.

export const APP_TZ = "America/Manaus";
const MANAUS_OFFSET = "-04:00"; // sem horário de verão

const fullFmt = new Intl.DateTimeFormat("pt-BR", {
  timeZone: APP_TZ,
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

const dayKeyFmt = new Intl.DateTimeFormat("en-CA", {
  timeZone: APP_TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** Ex.: "sex., 11/12, 23:59" */
export function formatManaus(iso: string | Date): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return fullFmt.format(d).replace(/\s+/g, " ");
}

/** Data de calendário em Manaus no formato YYYY-MM-DD. */
export function manausDay(d: Date): string {
  return dayKeyFmt.format(d);
}

function dayDiff(a: string, b: string): number {
  return Math.round((Date.parse(`${a}T00:00:00Z`) - Date.parse(`${b}T00:00:00Z`)) / 86_400_000);
}

/** Rótulo relativo: "atrasado", "hoje", "amanhã", "em N dias" (null se ≥ 8 dias). */
export function relativeLabel(iso: string, now: Date = new Date()): string | null {
  const due = new Date(iso);
  if (due.getTime() < now.getTime()) return "atrasado";
  const diff = dayDiff(manausDay(due), manausDay(now));
  if (diff === 0) return "hoje";
  if (diff === 1) return "amanhã";
  if (diff < 8) return `em ${diff} dias`;
  return null;
}

/** Valor para <input type="datetime-local"> (horário de Manaus). */
export function toManausInput(iso: string): string {
  const d = new Date(iso);
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone: APP_TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(d)
      .map((p) => [p.type, p.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

/** "2026-12-14T18:00" (digitado como horário de Manaus) → ISO com offset de Manaus. */
export function fromManausInput(value: string): string {
  return `${value}:00${MANAUS_OFFSET}`;
}
