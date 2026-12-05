import { listXuiClients, type XuiNativeClient } from "@/services/xuiClients";

export * from "./xuiIndicators";

export async function loadDashboardXuiClients(): Promise<XuiNativeClient[]> {
  const records: XuiNativeClient[] = [];
  const seen = new Set<string>();

  for (let offset = 0; offset <= 1000000; offset += 100) {
    const result = await listXuiClients(100, offset);

    for (const client of result.records) {
      if (!client.id || seen.has(client.id)) {
        throw new Error("Listagem XUI alterada durante a consulta.");
      }

      seen.add(client.id);
      records.push(client);
    }

    if (!result.hasMore) {
      return records;
    }

    if (result.records.length !== 100) {
      throw new Error("Paginação XUI incompleta.");
    }
  }

  throw new Error("Limite de consulta XUI atingido.");
}
