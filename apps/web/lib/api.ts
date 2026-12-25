const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }

  get isUnauthenticated(): boolean {
    return this.status === 401;
  }
}

/** Toutes les requêtes portent le cookie de session : il est httpOnly, jamais lu en JS. */
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError("Le serveur est injoignable. Vérifiez qu'il est démarré.", 0);
  }

  if (!response.ok) {
    throw new ApiError(await readError(response), response.status);
  }

  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      const first = body.detail[0] as { msg?: string } | undefined;
      if (first?.msg) return first.msg;
    }
  } catch {
    // Corps illisible : on retombe sur un message générique.
  }
  return "La requête a échoué.";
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

export type ProjectStatus =
  | "brouillon"
  | "en_production"
  | "a_valider"
  | "pret"
  | "publie"
  | "echec";

export type VideoFormat = "9:16" | "1:1" | "16:9";

export type AuthProvider = "google" | "github";

export interface User {
  id: string;
  email: string;
  display_name: string;
  avatar_url: string | null;
  role: "membre" | "editeur" | "admin";
  monthly_video_quota: number;
  videos_used_this_period: number;
  quota_remaining: number;
  created_at: string;
}

export interface Project {
  id: string;
  title: string;
  idea: string;
  status: ProjectStatus;
  video_format: VideoFormat;
  target_duration_seconds: number;
  language: string;
  tone: string | null;
  requires_human_review: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProjectPage {
  items: Project[];
  total: number;
  limit: number;
  offset: number;
}

export interface NewProject {
  idea: string;
  title?: string;
  video_format?: VideoFormat;
  target_duration_seconds?: number;
  language?: string;
}

export const auth = {
  me: () => apiFetch<User>("/auth/me"),
  providers: () => apiFetch<{ available: AuthProvider[] }>("/auth/providers"),
  logout: () => apiFetch<void>("/auth/logout", { method: "POST" }),
  loginUrl: (provider: AuthProvider) => `${API_URL}/auth/${provider}/login`,
};

export const projects = {
  list: (status?: ProjectStatus) =>
    apiFetch<ProjectPage>(`/projects${status ? `?statut=${status}` : ""}`),
  get: (id: string) => apiFetch<Project>(`/projects/${id}`),
  validate: (id: string) =>
    apiFetch<Project>(`/projects/${id}/validation`, { method: "POST" }),
  create: (payload: NewProject) =>
    apiFetch<Project>("/projects", { method: "POST", body: JSON.stringify(payload) }),
  update: (id: string, payload: Partial<NewProject & { status: ProjectStatus }>) =>
    apiFetch<Project>(`/projects/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  remove: (id: string) => apiFetch<void>(`/projects/${id}`, { method: "DELETE" }),
};

export type SourceKind = "verset" | "hadith";
export type SourceGrade = "mutawatir" | "sahih" | "hasan" | "daif";

export interface Source {
  id: string;
  kind: SourceKind;
  reference: string;
  collection: string;
  chapter_name: string | null;
  text_arabic: string | null;
  translations: Record<string, string>;
  grade: SourceGrade;
  attribution: string | null;
  themes: string[];
  label: string;
}

export interface SourcePage {
  items: Source[];
  total: number;
  limit: number;
  offset: number;
}

export const sources = {
  search: (params: { q?: string; theme?: string; limit?: number; offset?: number }) => {
    const search = new URLSearchParams();
    if (params.q) search.set("q", params.q);
    if (params.theme) search.set("theme", params.theme);
    search.set("limit", String(params.limit ?? 20));
    search.set("offset", String(params.offset ?? 0));
    return apiFetch<SourcePage>(`/sources?${search}`);
  },
  themes: () => apiFetch<{ themes: string[] }>("/sources/themes"),
};

export type SceneRole =
  | "accroche"
  | "contexte"
  | "citation"
  | "explication"
  | "conclusion";

export interface Scene {
  id: string;
  position: number;
  role: SceneRole;
  narration: string;
  on_screen_text: string | null;
  visual_intent: string;
  duration_seconds: number;
  sources: Source[];
}

export interface Script {
  id: string;
  generator: string;
  language: string;
  is_compliant: boolean;
  compliance_notes: string | null;
  estimated_duration: number;
  scenes: Scene[];
}

export const script = {
  get: (projectId: string) => apiFetch<Script>(`/projects/${projectId}/script`),
  generate: (projectId: string) =>
    apiFetch<Script>(`/projects/${projectId}/script`, { method: "POST" }),
};

export type JobStage =
  | "idee" | "script" | "sources" | "controle" | "voix"
  | "alignement" | "visuels" | "montage" | "rendu" | "publication";

export type JobStatus = "en_attente" | "en_cours" | "termine" | "echec" | "annule";

export interface JobStep {
  stage: JobStage;
  position: number;
  status: JobStatus;
  detail: string | null;
  error: string | null;
  duration_seconds: number | null;
}

export interface Job {
  id: string;
  project_id: string;
  status: JobStatus;
  current_stage: JobStage | null;
  error: string | null;
  attempt: number;
  progress: number;
  is_finished: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  steps: JobStep[];
}

export const job = {
  get: (projectId: string) => apiFetch<Job>(`/projects/${projectId}/job`),
  start: (projectId: string, autonome = false) =>
    apiFetch<Job>(`/projects/${projectId}/job?autonome=${autonome}`, { method: "POST" }),
  retry: (projectId: string) =>
    apiFetch<Job>(`/projects/${projectId}/job/retry`, { method: "POST" }),

  /**
   * Flux de progression. Le navigateur garde la connexion ouverte : pas de
   * sondage en boucle, et l'avancement s'affiche dès qu'il change.
   * Retourne la fonction qui ferme le flux.
   */
  watch: (projectId: string, onUpdate: (job: Job) => void, onEnd?: () => void) => {
    const source = new EventSource(`${API_URL}/projects/${projectId}/job/events`, {
      withCredentials: true,
    });
    source.addEventListener("progression", (event) => {
      onUpdate(JSON.parse((event as MessageEvent).data) as Job);
    });
    source.addEventListener("fin", () => {
      source.close();
      onEnd?.();
    });
    source.onerror = () => {
      source.close();
      onEnd?.();
    };
    return () => source.close();
  },
};

export type MediaKind =
  | "fond" | "audio" | "texture" | "voix"
  | "sous_titres" | "video" | "miniature";

export interface MediaAsset {
  id: string;
  kind: MediaKind;
  mime_type: string;
  bytes_size: number;
  duration_seconds: number | null;
  producer: string;
}

export const assets = {
  list: (projectId: string) => apiFetch<MediaAsset[]>(`/projects/${projectId}/media`),
  /** URL directe du fichier ; le serveur vérifie le propriétaire. */
  fileUrl: (projectId: string, assetId: string) =>
    `${API_URL}/projects/${projectId}/media/${assetId}/fichier`,
};

export type PublicationStatus = "en_attente" | "envoyee" | "publiee" | "echec";

export interface PublicationAttempt {
  number: number;
  succeeded: boolean;
  http_status: number | null;
  message: string | null;
  at: string;
}

export interface Publication {
  id: string;
  platform: string;
  status: PublicationStatus;
  external_id: string | null;
  external_url: string | null;
  caption: string;
  attempts: number;
  last_error: string | null;
  published_at: string | null;
  tries: PublicationAttempt[];
}

export interface Readiness {
  autonomous_ready: boolean;
  reasons: string[];
}

export const publication = {
  get: (projectId: string) => apiFetch<Publication>(`/projects/${projectId}/publication`),
  readiness: (projectId: string) =>
    apiFetch<Readiness>(`/projects/${projectId}/publication/pret`),
  send: (projectId: string) =>
    apiFetch<Publication>(`/projects/${projectId}/publication`, { method: "POST" }),
};

export interface SocialAccount {
  id: string;
  platform: string;
  handle: string | null;
  scopes: string | null;
  token_expires_at: string | null;
  is_token_expired: boolean;
}

export interface AccountsResponse {
  accounts: SocialAccount[];
  tiktok_configured: boolean;
}

export const accounts = {
  list: () => apiFetch<AccountsResponse>("/comptes"),
  linkUrl: () => `${API_URL}/comptes/tiktok/lier`,
  unlink: (id: string) =>
    apiFetch<void>(`/comptes/${id}`, { method: "DELETE" }),
};
