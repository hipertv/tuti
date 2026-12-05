import type { XuiNativeClient } from "@/services/xuiClients";
export type NativeState = "active" | "trial" | "inactive" | "unknown";

export function nativeState(client: XuiNativeClient, now = Date.now()): NativeState {
  if (
    client.status === "REMOTE_MISSING" ||
    client.status === "DIVERGENT" ||
    client.syncStatus === "divergent" ||
    client.syncStatus === "remote_missing"
  ) {
    return "unknown";
  }

  if (
    client.enabled === false ||
    client.adminEnabled === false ||
    client.status === "BLOCKED" ||
    client.status === "EXPIRED"
  ) {
    return "inactive";
  }

  if (!Number.isFinite(client.expiresAt) || client.expiresAt <= 0) {
    return "unknown";
  }

  if (client.expiresAt * 1000 <= now) {
    return "inactive";
  }

  if (client.status !== "ACTIVE" || client.enabled !== true || client.adminEnabled !== true) {
    return "unknown";
  }

  return client.isTrial ? "trial" : "active";
}

const dateFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Sao_Paulo",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
export function dateKey(value: number): string {
  const parts = dateFormatter.formatToParts(new Date(value));
  const get = (key: string) => parts.find((part) => part.type === key)?.value || "";

  return `${get("year")}-${get("month")}-${get("day")}`;
}

export function offsetKey(key: string, days: number): string {
  const date = new Date(`${key}T12:00:00Z`);

  date.setUTCDate(date.getUTCDate() + days);

  return date.toISOString().slice(0, 10);
}

export function nativeDashboardMetrics(records: XuiNativeClient[], now = Date.now()) {
  const today = dateKey(now);

  const groups = {
    active: 0,
    trial: 0,
    inactive: 0,
    unknown: 0,
  };

  const verifiedDates = records
    .map((c) => Date.parse(c.lastSyncAt))
    .filter((t) => Number.isFinite(t) && t <= now);
  const latestSync = verifiedDates.reduce<number | null>(
    (latest, t) => (latest === null || t > latest ? t : latest),
    null,
  );
  const pending = records.filter(
    (c) => c.syncStatus !== "verified" || !(Date.parse(c.lastSyncAt) <= now),
  ).length;
  const unknownCreated = records.filter((c) => !(Date.parse(c.created) <= now)).length;
  const createdByDay = new Map<string, number>();

  const expiryByDay = new Map<string, XuiNativeClient[]>();

  for (const client of records) {
    groups[nativeState(client, now)]++;

    const created = Date.parse(client.created);

    if (Number.isFinite(created) && created <= now) {
      const key = dateKey(created);

      createdByDay.set(key, (createdByDay.get(key) || 0) + 1);
    }

    if (Number.isFinite(client.expiresAt) && client.expiresAt > 0) {
      const key = dateKey(client.expiresAt * 1000);

      const group = expiryByDay.get(key) || [];

      group.push(client);

      expiryByDay.set(key, group);
    }
  }

  const newClients = Array.from({ length: 30 }, (_, index) => {
    const key = offsetKey(today, index - 29);

    return {
      key,
      dia: `${key.slice(8, 10)}/${key.slice(5, 7)}`,
      valor: createdByDay.get(key) || 0,
    };
  });

  const expired = records.filter(
    (client) =>
      nativeState(client, now) === "inactive" &&
      Number.isFinite(client.expiresAt) &&
      client.expiresAt * 1000 <= now &&
      client.expiresAt * 1000 >= now - 7 * 86400000,
  );

  const upcoming = records.filter((client) => {
    const status = nativeState(client, now);

    return (
      (status === "active" || status === "trial") &&
      client.expiresAt * 1000 > now &&
      client.expiresAt * 1000 <= now + 7 * 86400000
    );
  });

  const dueToday = upcoming.filter((client) => dateKey(client.expiresAt * 1000) === today).length;

  const dueIn5Days = upcoming.filter(
    (client) => dateKey(client.expiresAt * 1000) <= offsetKey(today, 5),
  ).length;

  return {
    ...groups,
    total: records.length,
    latestSync,
    pending,
    unknownCreated,
    newClients,
    expired,
    upcoming,
    dueToday,
    dueIn5Days,
    expiryByDay,
  };
}

export const initialFilters = {
  plan: "",
  test: "",
  sync: "",
  connections: "",
  createdFrom: "",
  createdTo: "",
  expiresFrom: "",
  expiresTo: "",
};
export function matchesClient(
  c: XuiNativeClient,
  f: typeof initialFilters,
  quick: string | null,
  now: number,
) {
  if (f.plan && f.plan !== c.planId) return false;
  if (f.test && (f.test === "yes") !== c.isTrial) return false;
  if (f.sync && f.sync !== c.syncStatus) return false;
  if (f.connections && Number(f.connections) !== c.connections) return false;
  const end = c.expiresAt > 0 ? c.expiresAt * 1000 : NaN;
  function within(time: number, start: string, finish: string) {
    if (!start && !finish) return true;
    if (!Number.isFinite(time)) return false;
    const day = dateKey(time);
    return (!start || day >= start) && (!finish || day <= finish);
  }
  if (
    !within(Date.parse(c.created), f.createdFrom, f.createdTo) ||
    !within(end, f.expiresFrom, f.expiresTo)
  )
    return false;
  if (!quick) return true;
  const status = nativeState(c, now);
  const upcoming =
    (status === "active" || status === "trial") && end > now && end <= now + 7 * 86400000;
  if (quick === "vence-7d") return upcoming;
  if (quick === "vencidos-7d")
    return status === "inactive" && end <= now && end >= now - 7 * 86400000;
  if (quick === "vence-hoje") return upcoming && dateKey(end) === dateKey(now);
  if (quick === "vence-5d") return upcoming && dateKey(end) <= offsetKey(dateKey(now), 5);
  return quick !== "conexoes";
}
