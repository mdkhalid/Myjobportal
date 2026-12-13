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
  me: () => apiFetch<UserOut>("/api/v1/users/me"),
};
