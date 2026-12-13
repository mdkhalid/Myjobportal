export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  role: string;
  email_verified: boolean;
  created_at: string | null;
}

export interface TokenPairOut {
  user: UserOut;
  access_token: string;
  refresh_token: string;
  expires_in: number;
}

export interface ProfileOut {
  headline: string | null;
  summary: string | null;
  location: string | null;
  country: string | null;
  timezone: string | null;
  years_experience: number | null;
  desired_titles: string[];
  desired_locations: string[];
  remote_pref: string;
  min_salary: number | null;
  salary_currency: string | null;
  employment_types: string[];
  skills: unknown[];
  links: Record<string, unknown>;
  excluded_companies: string[];
  preferences: Record<string, unknown>;
}

export interface MeOut extends UserOut {
  profile: ProfileOut | null;
}

export interface ParsedResume {
  contact?: {
    name?: string;
    email?: string;
    phone?: string;
    location?: string;
    links?: Record<string, string>;
  };
  headline?: string;
  summary?: string;
  skills?: string[];
  experience?: Array<Record<string, unknown>>;
  education?: Array<Record<string, unknown>>;
  projects?: Array<Record<string, unknown>>;
  certifications?: Array<Record<string, unknown>>;
  languages?: Array<Record<string, unknown>>;
  confidence?: Record<string, number>;
  [key: string]: unknown;
}

export interface ResumeOut {
  id: string;
  kind: string;
  title: string | null;
  parse_status: string;
  parsed: ParsedResume | null;
  confidence: Record<string, unknown> | null;
  version: number;
  created_at: string | null;
}

export interface CompanyOut {
  id: string | null;
  name: string;
  logo_url: string | null;
}

export interface JobCardOut {
  id: string;
  title: string;
  company: CompanyOut;
  location: string | null;
  country: string | null;
  region: string | null;
  remote_type: string;
  employment_type: string;
  seniority: string;
  salary: Record<string, unknown> | null;
  posted_at: string | null;
  tags: string[];
  is_saved: boolean;
}

export interface JobDetailOut extends JobCardOut {
  description: string;
  description_html: string | null;
  apply_url: string;
  source: string | null;
  first_seen_at: string | null;
}

export interface JobPageOut {
  items: JobCardOut[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface MatchOut {
  id: string;
  score: number;
  score_breakdown: Record<string, unknown>;
  job: JobCardOut;
  missing_skills: string[];
  rationale: Record<string, unknown> | null;
  status: string;
  created_at: string | null;
}

export interface MatchPageOut {
  items: MatchOut[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface GenerationOut {
  id: string;
  type: string;
  status: string;
  job_id: string;
  resume_id: string;
  result: Record<string, unknown> | null;
  validation: Record<string, unknown> | null;
  pdf_available: boolean;
  prompt_version: string | null;
  model: string | null;
  error: string | null;
  created_at: string | null;
  completed_at: string | null;
}

export interface ApplicationOut {
  id: string;
  job: JobCardOut | null;
  resume_id: string | null;
  generation_id: string | null;
  status: string;
  method: string;
  applied_at: string | null;
  notes: string | null;
  next_action_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

const ACCESS_KEY = "myjobportal.access_token";
const REFRESH_KEY = "myjobportal.refresh_token";

export const memoryTokens = {
  access: null as string | null,
  refresh: null as string | null,
};

export function getAccessToken(): string | null {
  return memoryTokens.access ?? sessionStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken(): string | null {
  return memoryTokens.refresh ?? sessionStorage.getItem(REFRESH_KEY);
}

export function setTokens(access: string, refresh: string): void {
  memoryTokens.access = access;
  memoryTokens.refresh = refresh;
  sessionStorage.setItem(ACCESS_KEY, access);
  sessionStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens(): void {
  memoryTokens.access = null;
  memoryTokens.refresh = null;
  sessionStorage.removeItem(ACCESS_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const body = await response.json();
    const code = body?.error?.code ?? "UNKNOWN";
    const message = body?.error?.message ?? response.statusText;
    return new ApiError(response.status, code, message);
  } catch {
    return new ApiError(response.status, "UNKNOWN", response.statusText);
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh = getRefreshToken();
  if (!refresh) return null;
  const response = await fetch("/api/v1/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!response.ok) {
    clearTokens();
    return null;
  }
  const data = (await response.json()) as TokenPairOut;
  setTokens(data.access_token, data.refresh_token);
  return data.access_token;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  retryOn401 = true,
): Promise<T> {
  const headers = new Headers(init.headers ?? {});
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!headers.has("Content-Type") && init.body) headers.set("Content-Type", "application/json");

  const response = await fetch(path, { ...init, headers, credentials: "include" });
  if (response.status === 401 && retryOn401 && !path.includes("/auth/")) {
    const newToken = await refreshAccessToken();
    if (newToken) return apiFetch<T>(path, init, false);
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  signup: (email: string, password: string, full_name: string) =>
    apiFetch<TokenPairOut>("/api/v1/auth/signup", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }),
  login: (email: string, password: string) =>
    apiFetch<TokenPairOut>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => {
    const refresh_token = getRefreshToken();
    if (refresh_token) {
      void apiFetch("/api/v1/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token }),
      }).catch(() => undefined);
    }
    clearTokens();
  },
  me: () => apiFetch<MeOut>("/api/v1/users/me"),
  patchProfile: (patch: Partial<ProfileOut>) =>
    apiFetch<ProfileOut>("/api/v1/users/me/profile", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  uploadResume: (file: File, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return apiFetch<{ resume_id: string; task_id: string; status: string }>("/api/v1/resumes", {
      method: "POST",
      body: form,
    });
  },
  listResumes: (kind?: string) =>
    apiFetch<ResumeOut[]>(`/api/v1/resumes${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  getResume: (id: string) => apiFetch<ResumeOut>(`/api/v1/resumes/${id}`),
  patchResume: (id: string, parsed: ParsedResume) =>
    apiFetch<ResumeOut>(`/api/v1/resumes/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ parsed }),
    }),
  deleteResume: (id: string) =>
    apiFetch<void>(`/api/v1/resumes/${id}`, { method: "DELETE" }),
  listJobs: (params: Record<string, string | number | undefined>) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const qs = search.toString();
    return apiFetch<JobPageOut>(`/api/v1/jobs${qs ? `?${qs}` : ""}`);
  },
  getJob: (id: string) => apiFetch<JobDetailOut>(`/api/v1/jobs/${id}`),
  saveJob: (id: string) => apiFetch<void>(`/api/v1/jobs/${id}/save`, { method: "POST" }),
  dismissJob: (id: string) => apiFetch<void>(`/api/v1/jobs/${id}/dismiss`, { method: "POST" }),
  listMatches: (params: Record<string, string | number | undefined>) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const qs = search.toString();
    return apiFetch<MatchPageOut>(`/api/v1/matches${qs ? `?${qs}` : ""}`);
  },
  runMatches: (resumeId?: string) =>
    apiFetch<{ task_id: string; status: string }>("/api/v1/matches/run", {
      method: "POST",
      body: JSON.stringify({ resume_id: resumeId ?? null }),
    }),
  matchFeedback: (matchId: string, action: string) =>
    apiFetch<void>(`/api/v1/matches/${matchId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  createGeneration: (payload: { job_id: string; resume_id: string; type?: string; style?: string }) =>
    apiFetch<{ generation_id: string; task_id: string; status: string }>("/api/v1/generations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getGeneration: (id: string) => apiFetch<GenerationOut>(`/api/v1/generations/${id}`),
  listGenerations: (jobId?: string) =>
    apiFetch<GenerationOut[]>(`/api/v1/generations${jobId ? `?job_id=${encodeURIComponent(jobId)}` : ""}`),
  generationDownload: (id: string) =>
    apiFetch<{ url: string | null; expires_in: number }>(`/api/v1/generations/${id}/download`),
  createApplication: (payload: {
    job_id: string;
    resume_id?: string | null;
    generation_id?: string | null;
    method?: string;
    notes?: string;
  }) =>
    apiFetch<ApplicationOut>("/api/v1/applications", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listApplications: (status?: string) =>
    apiFetch<ApplicationOut[]>(`/api/v1/applications${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  patchApplication: (id: string, patch: { status?: string; note?: string; next_action_at?: string; notes?: string }) =>
    apiFetch<ApplicationOut>(`/api/v1/applications/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  getTask: (id: string) =>
    apiFetch<{ id: string; name: string; status: string; progress: number; stage: string; error: string | null }>(
      `/api/v1/tasks/${id}`,
    ),
};
