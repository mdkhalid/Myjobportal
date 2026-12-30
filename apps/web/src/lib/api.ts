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

export interface RoadmapStepOut {
  skill: string;
  priority: number;
  share: number;
  why: string;
  actions: string[];
}

export interface SkillRoadmapOut {
  items: RoadmapStepOut[];
  matches_considered: number;
  total_gap_mentions: number;
  generated_by: string;
}

export interface SalaryBandOut {
  min: number | null;
  p25: number | null;
  median: number | null;
  p75: number | null;
  max: number | null;
}

export interface SalaryPercentilesOut {
  p10: number | null;
  p25: number | null;
  p50: number | null;
  p75: number | null;
  p90: number | null;
}

export interface SalaryInsightsOut {
  currency: string;
  sample_size: number;
  window_days: number;
  sources: string[];
  band: SalaryBandOut;
  percentiles: SalaryPercentilesOut;
  warnings: string[];
}

export interface StarScaffoldOut {
  situation: string;
  task: string;
  action: string;
  result: string;
  fact_ids: string[];
}

export interface InterviewQuestionOut {
  kind: string;
  skill: string | null;
  question: string;
  why: string;
  star: StarScaffoldOut | null;
}

export interface InterviewPrepOut {
  job_id: string;
  job_title: string;
  questions: InterviewQuestionOut[];
  generated_by: string;
}

export interface DayActionOut {
  day: number;
  kind: string;
  title: string;
}

export interface CareerPlanOut {
  summary: string;
  days: DayActionOut[];
  generated_by: string;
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
  style: string;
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

export interface BatchItemOut {
  id: string;
  job_id: string;
  stage: string;
  message: string | null;
  attempts: number;
  error: string | null;
  resume_id: string | null;
  generation_id: string | null;
  application_id: string | null;
  position: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface PreflightQuotaOut {
  quotas: Record<string, QuotaMetric>;
  accepted: number;
  sufficient: boolean;
  shortfalls: Record<string, number>;
}

export interface PreflightOut {
  accepted: string[];
  exclusions: Array<{ job_id: string; reason: string }>;
  total_requested: number;
  estimated_cost_usd: number;
  portals: string[];
  consents_required: string[];
  quota?: PreflightQuotaOut | null;
}

export interface BatchOut {
  id: string;
  status: string;
  selection: Record<string, unknown>;
  options: Record<string, unknown>;
  total: number;
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  skipped: number;
  awaiting_user: number;
  estimated_cost_usd: number | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface BatchDetailOut extends BatchOut {
  items: BatchItemOut[];
  preflight: PreflightOut | null;
}

export interface PortalOut {
  id: string;
  domain: string;
  name: string;
  version: string;
  status: string;
  capabilities: string[];
  account: { status: string; last_used_at: string | null };
  consent_required: boolean;
  account_creation_enabled: boolean;
  account_creation_consent: boolean;
}

export interface PortalAccountOut {
  id: string;
  adapter_id: string;
  domain: string;
  status: string;
  login_identifier: string | null;
  has_credentials: boolean;
  session_expires_at: string | null;
  last_used_at: string | null;
  consented_at: string | null;
}

export interface ConsentOut {
  id: string;
  scope: string;
  adapter_id: string | null;
  granted: boolean;
  version: string;
  created_at: string | null;
}

export interface ConnectOut {
  connection_id: string;
  status: string;
  live_view_url: string | null;
  expires_at: string | null;
  verification_required: boolean;
  handoff_reason: string | null;
}

export interface AdapterCanaryCheckOut {
  name: string;
  ok: boolean;
  detail: string;
}

export interface AdapterCanaryOut {
  status: string;
  ran_at: string | null;
  fixture_version: string | null;
  adapter_version: string | null;
  failure_reasons: string[];
  checks: AdapterCanaryCheckOut[];
}

export interface AdapterAdminOut extends PortalOut {
  account_count: number;
  tos_review_status: string | null;
  canary: AdapterCanaryOut | null;
}

export interface FactOut {
  id: string;
  kind: string;
  fact_key: string;
  value: unknown;
  source: string;
  confidence: number | null;
  confirmed_at: string | null;
  version: number;
  superseded_by: string | null;
  last_used_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AnswerOut {
  id: string;
  question_text: string;
  question_key: string;
  answer: unknown;
  answer_type: string;
  source: string;
  consent_to_reuse: boolean;
  confirmed_at: string | null;
  version: number;
  last_used_at: string | null;
  use_count: number;
  score: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface PreferenceSignalOut {
  id: string;
  job_id: string | null;
  action: string;
  weight: number;
  features: Record<string, unknown>;
  created_at: string | null;
}

export interface PreferencesOut {
  enabled: boolean;
  weights: Record<string, Record<string, number>>;
  signal_count: number;
  signals: PreferenceSignalOut[];
  updated_at: string | null;
}

export interface NotificationChannelPref {
  in_app: boolean;
  email: boolean;
}

export interface NotificationPreferencesOut {
  channels: Record<string, NotificationChannelPref>;
  digest_frequency: "off" | "daily" | "weekly";
  quiet_hours_enabled: boolean;
  quiet_hours_start: number;
  quiet_hours_end: number;
  quiet_hours_timezone: string;
  email_unsubscribed: boolean;
}

export interface AdminSourceOut {
  id: string;
  name: string;
  type: string;
  enabled: boolean;
  config: Record<string, unknown>;
  health: string;
  last_synced_at: string | null;
  last_error: string | null;
  job_count: number;
  active_job_count: number;
  expired_job_count: number;
  archived_job_count: number;
  jobs_last_24h: number;
  jobs_last_7d: number;
  created_at: string | null;
}

export interface AdminFlagOut {
  key: string;
  environment: string;
  enabled: boolean;
  source: string;
  default_enabled: boolean;
  description: string;
  updated_by: string | null;
  updated_at: string | null;
}

export interface FeedbackSignalOut {
  id: string;
  user_id: string;
  job_id: string | null;
  action: string;
  weight: number;
  company: string | null;
  created_at: string | null;
}

export interface FeedbackSummaryOut {
  totals: Array<{ action: string; count: number }>;
  top_saved_companies: Array<{ company: string; count: number }>;
  top_dismissed_companies: Array<{ company: string; count: number }>;
  top_applied_companies: Array<{ company: string; count: number }>;
  recent_signals: FeedbackSignalOut[];
}

export interface MemoryExportStatusOut {
  task_id: string;
  status: string;
  download_url: string | null;
  expires_at: string | null;
  counts: Record<string, number> | null;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface AgentStepOut {
  idx: number;
  tool: string;
  input_hash: string | null;
  output_hash: string | null;
  evidence_ok: boolean | null;
  latency_ms: number | null;
}

export interface AgentRunOut {
  id: string;
  kind: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  model: string | null;
  steps: number;
  error: string | null;
  created_at: string | null;
  finished_at: string | null;
}

export interface AgentRunDetailOut extends AgentRunOut {
  step_records: AgentStepOut[];
}

export interface AgentClarificationOut {
  id: string;
  kind: string;
  fact_key: string;
  question: string;
  context: Record<string, unknown>;
  status: string;
  answer: unknown;
  answered_at: string | null;
  run_id: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApplyAttemptOut {
  id: string;
  job_id: string;
  batch_item_id: string | null;
  adapter_id: string | null;
  resume_version: number;
  stage: string;
  dry_run: boolean;
  evidence: Record<string, unknown>;
  error: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface SavedSearchOut {
  id: string;
  name: string;
  filters: Record<string, unknown>;
  min_score: number;
  alerts_enabled: boolean;
  last_run_at: string | null;
  created_at: string | null;
}

export interface EvaluateOut {
  saved_search_id: string;
  candidates: number;
  alerted: number;
  job_ids: string[];
  last_run_at: string | null;
}

export interface LiveViewCreateOut {
  attempt_id: string;
  session_id: string;
  status: string;
  expires_at: string | null;
  frame_url: string;
}

export interface SkillGapsOut {
  items: Array<{ skill: string; count: number }>;
  matches_considered: number;
}

export interface QuotaMetric {
  limit: number | null;
  used: number;
  remaining: number | null;
  percent: number | null;
  warning: boolean;
  exceeded: boolean;
  period: string;
  reset_at: string | null;
}

export interface UsageTotals {
  generations: number;
  generations_succeeded: number;
  agent_runs: number;
  applications: number;
  batches: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
}

export interface UsagePoint {
  date: string;
  generations: number;
  agent_runs: number;
  applications: number;
  cost_usd: number;
}

export interface UsageMeOut {
  period: Record<string, string | null>;
  totals: UsageTotals;
  quotas: Record<string, QuotaMetric>;
  daily: UsagePoint[];
  notes: string[];
}

export interface UsageModelBreakdown {
  model: string;
  generations: number;
  agent_runs: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
}

export interface UsagePurposeBreakdown {
  purpose: string;
  kind: string;
  count: number;
  cost_usd: number;
}

export interface TopUserUsage {
  user_id: string;
  email: string | null;
  generations: number;
  cost_usd: number;
}

export interface QuotaOverrideOut {
  user_id: string;
  email: string | null;
  overrides: Record<string, number | null>;
  updated_by: string | null;
  updated_at: string | null;
}

export interface AdminTaskOut {
  id: string;
  task_name: string;
  queue: string | null;
  status: string;
  user_id: string | null;
  attempts: number;
  error: string | null;
  correlation_id: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  payload?: Record<string, unknown>;
}

export interface AdminConsentOut {
  id: string;
  user_id: string;
  user_email: string | null;
  scope: string;
  adapter_id: string | null;
  granted: boolean;
  version: string;
  created_at: string | null;
}

export interface AuditLogOut {
  id: number;
  actor_id: string | null;
  action: string;
  entity: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  ip: string | null;
  created_at: string | null;
}

export interface AdminAgentRunOut {
  id: string;
  user_id: string | null;
  user_email: string | null;
  kind: string;
  status: string;
  model: string | null;
  steps: number;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_usd: number | null;
  error: string | null;
  created_at: string | null;
  finished_at: string | null;
}

export interface AdminAgentRunDetailOut extends AdminAgentRunOut {
  step_records: Array<{
    idx: number;
    tool: string;
    input_hash: string | null;
    output_hash: string | null;
    evidence_ok: boolean | null;
    latency_ms: number | null;
  }>;
}

export interface AdminBatchOut {
  id: string;
  user_id: string;
  user_email: string | null;
  status: string;
  total: number;
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  skipped: number;
  awaiting_user: number;
  estimated_cost_usd: number | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface AdminBatchDetailOut extends AdminBatchOut {
  items: Array<{
    id: string;
    job_id: string;
    stage: string;
    message: string | null;
    attempts: number;
    error: string | null;
    generation_id: string | null;
    application_id: string | null;
    position: number;
    finished_at: string | null;
  }>;
}

export interface BreakGlassGrantOut {
  id: string;
  admin_id: string;
  user_id: string;
  user_email: string | null;
  reason: string;
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

export interface BreakGlassMemoryOut {
  exported_at: string;
  facts: Array<Record<string, unknown>>;
  answers: Array<Record<string, unknown>>;
  preferences: Record<string, unknown>;
  events: Array<Record<string, unknown>>;
}

export interface AdminUsageOut {
  period: Record<string, string | null>;
  users: number;
  totals: UsageTotals;
  budget: Record<string, number | null>;
  by_model: UsageModelBreakdown[];
  by_purpose: UsagePurposeBreakdown[];
  daily: UsagePoint[];
  top_users: TopUserUsage[];
  overrides: QuotaOverrideOut[];
  notes: string[];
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
  // Batches (Phase 2 control room)
  listBatches: () => apiFetch<BatchOut[]>("/api/v1/batches"),
  getBatch: (id: string) => apiFetch<BatchDetailOut>(`/api/v1/batches/${id}`),
  createBatch: (payload: {
    resume_id?: string | null;
    selection: { mode: string; job_ids?: string[]; min_score?: number | null };
    options?: { style?: string; cover_letter?: boolean; limit?: number | null; max_cost_usd?: number | null };
  }) => apiFetch<BatchDetailOut>("/api/v1/batches", { method: "POST", body: JSON.stringify(payload) }),
  startBatch: (id: string) =>
    apiFetch<BatchDetailOut>(`/api/v1/batches/${id}/start`, { method: "POST" }),
  pauseBatch: (id: string) =>
    apiFetch<BatchDetailOut>(`/api/v1/batches/${id}/pause`, { method: "POST" }),
  resumeBatch: (id: string) =>
    apiFetch<BatchDetailOut>(`/api/v1/batches/${id}/resume`, { method: "POST" }),
  cancelBatch: (id: string) =>
    apiFetch<BatchDetailOut>(`/api/v1/batches/${id}/cancel`, { method: "POST" }),
  retryBatchItem: (batchId: string, itemId: string) =>
    apiFetch<BatchDetailOut>(`/api/v1/batches/${batchId}/items/${itemId}/retry`, { method: "POST" }),
  batchHandoff: (batchId: string, itemId: string, answers: Record<string, unknown>, consentToReuse = false) =>
    apiFetch<ApplyAttemptOut>(`/api/v1/batches/${batchId}/handoff/${itemId}`, {
      method: "POST",
      body: JSON.stringify({ answers, consent_to_reuse_answers: consentToReuse }),
    }),
  // Agent + apply attempts
  runAgentMatch: (resumeId?: string | null, limit = 40) =>
    apiFetch<AgentRunDetailOut>("/api/v1/agent/match-runs", {
      method: "POST",
      body: JSON.stringify({ resume_id: resumeId ?? null, limit }),
    }),
  listAgentRuns: () => apiFetch<AgentRunOut[]>("/api/v1/agent/match-runs"),
  getAgentRun: (id: string) => apiFetch<AgentRunDetailOut>(`/api/v1/agent/match-runs/${id}`),
  listAgentClarifications: (status = "pending") =>
    apiFetch<AgentClarificationOut[]>(
      `/api/v1/agent/clarifications${status ? `?status=${encodeURIComponent(status)}` : ""}`,
    ),
  answerAgentClarification: (id: string, answer: unknown) =>
    apiFetch<AgentClarificationOut>(`/api/v1/agent/clarifications/${id}/answer`, {
      method: "POST",
      body: JSON.stringify({ answer }),
    }),
  getSkillGaps: () => apiFetch<SkillGapsOut>("/api/v1/matches/skill-gaps"),
  // Career intelligence (Phase 5)
  getSkillRoadmap: (params?: { min_score?: number; limit?: number; match_limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.min_score !== undefined) qs.set("min_score", String(params.min_score));
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.match_limit !== undefined) qs.set("match_limit", String(params.match_limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<SkillRoadmapOut>(`/api/v1/career/skill-roadmap${suffix}`);
  },
  getSalaryInsights: (params?: {
    currency?: string;
    title_contains?: string;
    region?: string;
    window_days?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.currency) qs.set("currency", params.currency);
    if (params?.title_contains) qs.set("title_contains", params.title_contains);
    if (params?.region) qs.set("region", params.region);
    if (params?.window_days !== undefined) qs.set("window_days", String(params.window_days));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<SalaryInsightsOut>(`/api/v1/career/salary-insights${suffix}`);
  },
  getInterviewPrep: (jobId: string) =>
    apiFetch<InterviewPrepOut>(`/api/v1/career/interview-prep/${jobId}`),
  getCareerPlan: (params?: { limit?: number; currency?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.currency) qs.set("currency", params.currency);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<CareerPlanOut>(`/api/v1/career/plan${suffix}`);
  },
  listSavedSearches: () =>
    apiFetch<{ items: SavedSearchOut[] }>("/api/v1/searches/saved"),
  createSavedSearch: (payload: {
    name: string;
    filters?: Record<string, unknown>;
    min_score?: number;
    alerts_enabled?: boolean;
  }) =>
    apiFetch<SavedSearchOut>("/api/v1/searches/saved", {
      method: "POST",
      body: JSON.stringify({ filters: {}, min_score: 70, alerts_enabled: true, ...payload }),
    }),
  patchSavedSearch: (
    id: string,
    patch: Partial<{ name: string; filters: Record<string, unknown>; min_score: number; alerts_enabled: boolean }>,
  ) =>
    apiFetch<SavedSearchOut>(`/api/v1/searches/saved/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteSavedSearch: (id: string) =>
    apiFetch<void>(`/api/v1/searches/saved/${id}`, { method: "DELETE" }),
  evaluateSavedSearch: (id: string) =>
    apiFetch<EvaluateOut>(`/api/v1/searches/saved/${id}/evaluate`, { method: "POST" }),
  evaluateAllSavedSearches: () =>
    apiFetch<{ searches_evaluated: number; candidates: number; alerted: number }>(
      "/api/v1/searches/saved/evaluate-all",
      { method: "POST" },
    ),
  createApplyAttempt: (batchId: string, itemId: string, dryRun = true) =>
    apiFetch<ApplyAttemptOut>("/api/v1/agent/apply/attempts", {
      method: "POST",
      body: JSON.stringify({ batch_id: batchId, item_id: itemId, dry_run: dryRun }),
    }),
  getApplyAttempt: (id: string) => apiFetch<ApplyAttemptOut>(`/api/v1/agent/apply/attempts/${id}`),
  createLiveView: (attemptId: string) =>
    apiFetch<LiveViewCreateOut>(`/api/v1/agent/apply/attempts/${attemptId}/live-view`, {
      method: "POST",
    }),
  liveViewFrame: async (attemptId: string): Promise<Blob> => {
    const token = getAccessToken();
    const response = await fetch(`/api/v1/agent/apply/attempts/${attemptId}/live-view/frame`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "include",
    });
    if (!response.ok) throw await parseError(response);
    return response.blob();
  },
  liveViewInput: (
    attemptId: string,
    payload: { action: string; field?: string | null; value?: string | null; url?: string | null },
  ) =>
    apiFetch<{ action: string; ok: boolean; final_url: string | null; blocker: string | null }>(
      `/api/v1/agent/apply/attempts/${attemptId}/live-view/input`,
      {
        method: "POST",
        body: JSON.stringify({ field: null, value: null, url: null, ...payload }),
      },
    ),
  closeLiveView: (attemptId: string) =>
    apiFetch<void>(`/api/v1/agent/apply/attempts/${attemptId}/live-view`, { method: "DELETE" }),
  // Portals & consents
  listPortals: () => apiFetch<PortalOut[]>("/api/v1/portals"),
  listPortalAccounts: () => apiFetch<PortalAccountOut[]>("/api/v1/portals/accounts"),
  connectPortal: (
    adapterId: string,
    payload: {
      mode?: string;
      consent_version?: string | null;
      account_creation_consent_version?: string | null;
      login_identifier?: string | null;
    },
  ) =>
    apiFetch<ConnectOut>(`/api/v1/portals/${adapterId}/connect`, {
      method: "POST",
      body: JSON.stringify({
        mode: "existing",
        consent_version: null,
        account_creation_consent_version: null,
        login_identifier: null,
        ...payload,
      }),
    }),
  revokePortal: (adapterId: string) =>
    apiFetch<void>(`/api/v1/portals/${adapterId}`, { method: "DELETE" }),
  listConsents: () => apiFetch<ConsentOut[]>("/api/v1/consents"),
  createConsent: (payload: { scope: string; adapter_id?: string | null; version: string; granted?: boolean }) =>
    apiFetch<ConsentOut>("/api/v1/consents", {
      method: "POST",
      body: JSON.stringify({ adapter_id: null, granted: true, ...payload }),
    }),
  listAdaptersAdmin: () => apiFetch<AdapterAdminOut[]>("/api/v1/admin/portals"),
  patchAdapterAdmin: (adapterId: string, status: string) =>
    apiFetch<AdapterAdminOut>(`/api/v1/admin/portals/${adapterId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  runAdapterCanary: (adapterId: string) =>
    apiFetch<AdapterAdminOut>(`/api/v1/admin/portals/${adapterId}/canary`, {
      method: "POST",
    }),
  // Notifications
  getNotificationPreferences: () =>
    apiFetch<NotificationPreferencesOut>("/api/v1/notifications/preferences"),
  updateNotificationPreferences: (payload: Partial<NotificationPreferencesOut>) =>
    apiFetch<NotificationPreferencesOut>("/api/v1/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  // Memory: facts, answers, preferences
  listFacts: (kind?: string) =>
    apiFetch<{ items: FactOut[] }>(`/api/v1/memory/facts${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  confirmFact: (id: string) =>
    apiFetch<FactOut>(`/api/v1/memory/facts/${id}/confirm`, { method: "POST" }),
  updateFact: (id: string, payload: { value?: unknown; source?: string }) =>
    apiFetch<FactOut>(`/api/v1/memory/facts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteFact: (id: string) => apiFetch<void>(`/api/v1/memory/facts/${id}`, { method: "DELETE" }),
  listAnswers: (q?: string) =>
    apiFetch<{ items: AnswerOut[] }>(`/api/v1/memory/answers${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createAnswer: (payload: { question_text: string; answer: unknown; answer_type?: string; consent_to_reuse?: boolean }) =>
    apiFetch<AnswerOut>("/api/v1/memory/answers", {
      method: "POST",
      body: JSON.stringify({ answer_type: "text", consent_to_reuse: false, ...payload }),
    }),
  confirmAnswer: (id: string) =>
    apiFetch<AnswerOut>(`/api/v1/memory/answers/${id}/confirm`, { method: "POST" }),
  deleteAnswer: (id: string) => apiFetch<void>(`/api/v1/memory/answers/${id}`, { method: "DELETE" }),
  getPreferences: () => apiFetch<PreferencesOut>("/api/v1/memory/preferences"),
  togglePreferences: (enabled: boolean) =>
    apiFetch<PreferencesOut>("/api/v1/memory/preferences/toggle", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  forgetPreferences: () => apiFetch<void>("/api/v1/memory/preferences", { method: "DELETE" }),
  requestMemoryExport: () =>
    apiFetch<{ task_id: string; status: string }>("/api/v1/memory/export", { method: "POST" }),
  getMemoryExport: (taskId: string) =>
    apiFetch<MemoryExportStatusOut>(`/api/v1/memory/export/${taskId}`),
  downloadMemoryExport: async (taskId: string): Promise<Blob> => {
    const token = getAccessToken();
    const response = await fetch(`/api/v1/memory/export/${taskId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "include",
    });
    if (!response.ok) throw await parseError(response);
    return response.blob();
  },
  // Usage, quotas & cost governance (Phase 2)
  getMyUsage: () => apiFetch<UsageMeOut>("/api/v1/usage/me"),
  getAdminUsage: () => apiFetch<AdminUsageOut>("/api/v1/admin/llm/usage"),
  setUserQuota: (userId: string, overrides: Record<string, number | null>) =>
    apiFetch<QuotaOverrideOut>(`/api/v1/admin/users/${userId}/quota`, {
      method: "POST",
      body: JSON.stringify({ overrides }),
    }),
  clearUserQuota: (userId: string) =>
    apiFetch<void>(`/api/v1/admin/users/${userId}/quota`, { method: "DELETE" }),
  listAdminSources: () => apiFetch<AdminSourceOut[]>("/api/v1/admin/sources"),
  createAdminSource: (payload: {
    name: string;
    type?: string;
    enabled?: boolean;
    config?: Record<string, unknown>;
  }) =>
    apiFetch<AdminSourceOut>("/api/v1/admin/sources", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAdminSource: (id: string) => apiFetch<AdminSourceOut>(`/api/v1/admin/sources/${id}`),
  patchAdminSource: (
    id: string,
    payload: {
      name?: string;
      type?: string;
      enabled?: boolean;
      config?: Record<string, unknown>;
    },
  ) =>
    apiFetch<AdminSourceOut>(`/api/v1/admin/sources/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteAdminSource: (id: string) =>
    apiFetch<void>(`/api/v1/admin/sources/${id}`, { method: "DELETE" }),
  syncAdminSource: (id: string) =>
    apiFetch<Record<string, unknown>>(`/api/v1/admin/sources/${id}/sync`, { method: "POST" }),
  listAdminFlags: (environment?: string) => {
    const search = new URLSearchParams();
    if (environment) search.set("environment", environment);
    const qs = search.toString();
    return apiFetch<AdminFlagOut[]>(`/api/v1/admin/flags${qs ? `?${qs}` : ""}`);
  },
  patchAdminFlag: (key: string, payload: { enabled: boolean; environment?: string }) =>
    apiFetch<AdminFlagOut>(`/api/v1/admin/flags/${encodeURIComponent(key)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getAdminFeedbackSummary: (limit?: number) => {
    const search = new URLSearchParams();
    if (limit) search.set("limit", String(limit));
    const qs = search.toString();
    return apiFetch<FeedbackSummaryOut>(
      `/api/v1/admin/feedback/summary${qs ? `?${qs}` : ""}`,
    );
  },
  listAdminTasks: (params?: { status?: string; task_name?: string; user_id?: string }) => {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (params?.task_name) search.set("task_name", params.task_name);
    if (params?.user_id) search.set("user_id", params.user_id);
    const qs = search.toString();
    return apiFetch<AdminTaskOut[]>(`/api/v1/admin/tasks${qs ? `?${qs}` : ""}`);
  },
  getAdminTask: (id: string) => apiFetch<AdminTaskOut>(`/api/v1/admin/tasks/${id}`),
  replayAdminTask: (id: string) =>
    apiFetch<AdminTaskOut>(`/api/v1/admin/tasks/${id}/replay`, { method: "POST" }),
  listAdminConsents: (params?: { user_id?: string; scope?: string; adapter_id?: string }) => {
    const search = new URLSearchParams();
    if (params?.user_id) search.set("user_id", params.user_id);
    if (params?.scope) search.set("scope", params.scope);
    if (params?.adapter_id) search.set("adapter_id", params.adapter_id);
    const qs = search.toString();
    return apiFetch<AdminConsentOut[]>(`/api/v1/admin/consents${qs ? `?${qs}` : ""}`);
  },
  listAuditLogs: (params?: { action?: string; entity?: string }) => {
    const search = new URLSearchParams();
    if (params?.action) search.set("action", params.action);
    if (params?.entity) search.set("entity", params.entity);
    const qs = search.toString();
    return apiFetch<AuditLogOut[]>(`/api/v1/admin/audit-logs${qs ? `?${qs}` : ""}`);
  },
  listAdminAgentRuns: () => apiFetch<AdminAgentRunOut[]>("/api/v1/admin/agent/runs"),
  getAdminAgentRun: (id: string) =>
    apiFetch<AdminAgentRunDetailOut>(`/api/v1/admin/agent/runs/${id}`),
  listAdminBatches: () => apiFetch<AdminBatchOut[]>("/api/v1/admin/batches"),
  getAdminBatch: (id: string) => apiFetch<AdminBatchDetailOut>(`/api/v1/admin/batches/${id}`),
  createBreakGlass: (payload: { user_id: string; reason: string; ttl_minutes?: number | null }) =>
    apiFetch<BreakGlassGrantOut>("/api/v1/admin/break-glass", {
      method: "POST",
      body: JSON.stringify({ ttl_minutes: null, ...payload }),
    }),
  listBreakGlass: () =>
    apiFetch<BreakGlassGrantOut[]>("/api/v1/admin/break-glass?active_only=true"),
  revokeBreakGlass: (id: string) =>
    apiFetch<BreakGlassGrantOut>(`/api/v1/admin/break-glass/${id}/revoke`, { method: "POST" }),
  getBreakGlassMemory: (userId: string, grantId: string) =>
    apiFetch<BreakGlassMemoryOut>(`/api/v1/admin/users/${userId}/memory`, {
      headers: { "X-Break-Glass-Grant": grantId },
    }),
};
