import { day, dateLabel, offset, type Business, type Reseller } from "./business-types.ts";

export const zone = "America/Sao_Paulo";
const clock = new Intl.DateTimeFormat("sv-SE", {
  timeZone: zone,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
export const localMinute = (instant: Date) => clock.format(instant).replace(" ", "T");
export const matches = (s: string, q: string) => {
  const clean = (x: string) =>
    x
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  return clean(s).includes(clean(q.trim()));
};
export type Period = { from: string; to: string };
export const inPeriod = (value: string, p: Period) =>
  !!value && (!p.from || value >= p.from) && (!p.to || value <= p.to);
export const invalidPeriod = (p: Period) => !!(p.from && p.to && p.from > p.to);
export function pastDays(today: string, n: number): Period {
  return n ? { from: offset(today, 1 - n), to: today } : { from: "", to: "" };
}

export function branchReport(
  data: Business,
  root: string,
  period: Period,
  filter: { role: string; status: string; scope: string },
) {
  const byParent = new Map<string, Reseller[]>();
  for (const row of data.resellers) {
    if (!byParent.has(row.parent_id)) byParent.set(row.parent_id, []);
    byParent.get(row.parent_id)!.push(row);
  }
  const queue = (byParent.get(root) || []).map((row) => ({ row, level: 1, direct: row.username }));
  const seen = new Set([root]),
    ids = new Set<string>();
  const levels = new Map<number, number>();
  const records: {
    row: Reseller;
    level: number;
    direct: string;
    created: boolean;
    due: boolean;
  }[] = [];
  let blocked = 0,
    monthly = 0,
    due = 0,
    created = 0,
    directCount = 0;
  for (let i = 0; i < queue.length; i++) {
    const { row, level, direct } = queue[i];
    if (seen.has(row.id)) throw Error("Hierarquia inconsistente.");
    seen.add(row.id);
    for (const child of byParent.get(row.id) || [])
      queue.push({ row: child, level: level + 1, direct });
    if (filter.role && row.role !== filter.role) continue;
    if (filter.status && row.effective_blocked !== (filter.status === "blocked")) continue;
    if ((filter.scope === "direct" && level !== 1) || (filter.scope === "nested" && level === 1))
      continue;
    const isNew = inPeriod(day(row.created_at), period),
      isDue = row.monthly && inPeriod(row.due_date, period);
    records.push({ row, level, direct, created: isNew, due: isDue });
    ids.add(row.id);
    levels.set(level, (levels.get(level) || 0) + 1);
    blocked += Number(row.effective_blocked);
    monthly += Number(row.monthly);
    due += Number(isDue);
    created += Number(isNew);
    directCount += Number(level === 1);
  }
  const renewals = data.renewals.filter((r) => ids.has(r.id) && inPeriod(day(r.at), period)).length;
  return { records, levels, blocked, monthly, due, created, directCount, renewals };
}

export function deadline(r: Reseller, now: string) {
  const stamp = r.due_date + "T" + r.due_time;
  if (stamp <= now) return "overdue";
  if (r.due_date === now.slice(0, 10)) return "today";
  return "future";
}
export type ReminderFilters = Period & {
  parent: string;
  query: string;
  when: string;
  status: string;
};
export function reminders(rows: Reseller[], f: ReminderFilters, now: string) {
  if (invalidPeriod(f)) return [];
  return rows
    .filter(
      (r) =>
        r.monthly &&
        r.parent_id === f.parent &&
        inPeriod(r.due_date, f) &&
        matches(r.username + " " + r.name, f.query) &&
        (!f.status || r.effective_blocked === (f.status === "blocked")) &&
        (!f.when ||
          (f.when === "week"
            ? r.due_date >= now.slice(0, 10) && r.due_date <= offset(now.slice(0, 10), 6)
            : deadline(r, now) === f.when)),
    )
    .sort(
      (a, b) =>
        (a.due_date + a.due_time).localeCompare(b.due_date + b.due_time) ||
        a.username.localeCompare(b.username, "pt-BR"),
    );
}

export const defaultMessage =
  "Olá, {revenda}! O vencimento da sua mensalidade está registrado para {data}, às {hora} (horário de Brasília). Para conferir a renovação, entre em contato com o responsável pelo painel.";
export function reminderText(r: Reseller, template: string) {
  const fields: Record<string, string> = {
    revenda: r.name || r.username,
    data: dateLabel(r.due_date),
    hora: r.due_time,
  };
  return template.replace(/\{(revenda|data|hora)\}/g, (_, key) => fields[key]).trim();
}

const utc = (d: Date) => d.toISOString().slice(0, 19).replace(/[-:]/g, "") + "Z";
// Verifica o horário civil com o fuso de São Paulo, independentemente do fuso do navegador.
function asUTC(row: Reseller) {
  const wall = row.due_date + "T" + row.due_time;
  const target = Date.parse(wall + ":00Z");
  if (!Number.isFinite(target)) throw Error("Confira a data e a hora do vencimento.");
  let t = target;
  for (let n = 0; n < 4; n++) {
    const local = localMinute(new Date(t));
    if (local === wall) return utc(new Date(t));
    t += target - Date.parse(local + ":00Z");
  }
  throw Error("O vencimento não corresponde a um horário válido em São Paulo.");
}
const escapeText = (s: string) =>
  s
    .split("\\")
    .join("\\\\")
    .replace(/\r\n?|\n/g, "\\n")
    .replace(/([,;])/g, "\\$1");
function fold(s: string) {
  const bytes = new TextEncoder();
  let line = "",
    length = 0;
  for (const char of s) {
    const size = bytes.encode(char).length;
    if (length + size > 75) {
      line += "\r\n ";
      length = 1;
    }
    line += char;
    length += size;
  }
  return line;
}
export function calendar(rows: Reseller[], now = new Date()) {
  if (!rows.length) throw Error("Selecione ao menos um vencimento.");
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Gestor XUI//Mensalistas//PT",
    "CALSCALE:GREGORIAN",
  ];
  const seen = new Set<string>();
  for (const r of rows) {
    if (!r.monthly || seen.has(r.id)) throw Error("Seleção de mensalistas inválida.");
    seen.add(r.id);
    const due = asUTC(r);
    lines.push(
      "BEGIN:VEVENT",
      "UID:" + encodeURIComponent(r.id) + "-" + due + "@gestor.invalid",
      "DTSTAMP:" + utc(now),
      "DTSTART:" + due,
      "SEQUENCE:" + r.revision,
      "CLASS:PRIVATE",
      "TRANSP:TRANSPARENT",
      "SUMMARY:" + escapeText("Vencimento · " + r.username),
      "DESCRIPTION:" +
        escapeText("Vencimento local de mensalista. Confira o ciclo no painel antes da renovação."),
      "END:VEVENT",
    );
  }
  return [...lines, "END:VCALENDAR"].map(fold).join("\r\n") + "\r\n";
}
