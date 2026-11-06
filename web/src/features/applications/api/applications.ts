import client from "@/shared/api/client";
import type {
  Application,
  ApplicationCreateData,
  ApplicationUpdateData,
} from "@/features/applications/types";

export async function listApplications(): Promise<Application[]> {
  const { data } = await client.get("/applications");
  return data;
}

export async function getApplication(id: string): Promise<Application> {
  const { data } = await client.get(`/applications/${id}`);
  return data;
}

export async function createApplication(input: ApplicationCreateData): Promise<Application> {
  const { data } = await client.post("/applications", input);
  return data;
}

export async function updateApplication(id: string, input: ApplicationUpdateData): Promise<Application> {
  const { data } = await client.patch(`/applications/${id}`, input);
  return data;
}

export async function deleteApplication(id: string): Promise<void> {
  await client.delete(`/applications/${id}`);
}

export async function recomputeApplicationRelevance(id: string): Promise<Application> {
  const { data } = await client.post(`/applications/${id}/relevance`);
  return data;
}

const pendingScans = new Map<string, Promise<Application>>();

export function scanApplication(id: string): Promise<Application> {
  const pending = pendingScans.get(id);
  if (pending) return pending;
  const request = (async () => {
    let { data } = await client.post<Application>(`/applications/${id}/scan`);
    // The server discards a scan overtaken by a save or job/CV-link change.
    // Follow it once with the latest saved snapshot, sharing that work across
    // the builder and application view. Continued edits remain visibly stale.
    if (data.cv_id && (data.scanner_status === "stale" || data.scanner_status === "needs_rescan" || data.scanner_status === "not_scanned")) {
      ({ data } = await client.post<Application>(`/applications/${id}/scan`));
    }
    return data;
  })();
  pendingScans.set(id, request);
  const clear = () => { pendingScans.delete(id); };
  void request.then(clear, clear);
  return request;
}
