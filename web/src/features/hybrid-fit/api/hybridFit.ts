import client from "@/shared/api/client";
import type {
  HybridFitSessionCreateResponse,
  HybridFitSessionStatusResponse,
  HybridFitStatusResponse,
} from "../types";

export async function getHybridFit(applicationId: string): Promise<HybridFitStatusResponse> {
  const { data } = await client.get<HybridFitStatusResponse>(`/applications/${applicationId}/hybrid-fit`);
  return data;
}

export async function createHybridFitSession(applicationId: string): Promise<HybridFitSessionCreateResponse> {
  const { data } = await client.post<HybridFitSessionCreateResponse>(`/applications/${applicationId}/hybrid-fit/sessions`);
  return data;
}

export async function getHybridFitSessionStatus(sessionId: string): Promise<HybridFitSessionStatusResponse> {
  const { data } = await client.get<HybridFitSessionStatusResponse>(`/hybrid-fit/sessions/${sessionId}`);
  return data;
}
