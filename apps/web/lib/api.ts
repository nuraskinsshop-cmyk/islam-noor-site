const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
  });

  if (!response.ok) {
    throw new ApiError(`Requête échouée : ${path}`, response.status);
  }

  return (await response.json()) as T;
}

export type PipelineStage =
  | "idee"
  | "script"
  | "sources"
  | "controle"
  | "voix"
  | "alignement"
  | "visuels"
  | "montage"
  | "rendu"
  | "publication";

export type JobStatus = "en_attente" | "en_cours" | "termine" | "echec";
