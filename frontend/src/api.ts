export const TOKEN_KEY = "twiggy_token";

export function getToken(): string {
  return (
    sessionStorage.getItem(TOKEN_KEY) ||
    sessionStorage.getItem("token") ||
    ""
  );
}

export function setToken(token: string) {
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem("token");
}

type ApiOptions = {
  method?: string;
  body?: any;
  auth?: boolean;
  headers?: Record<string, string>;
};

export async function api<T = any>(
  path: string,
  opts: ApiOptions = {}
): Promise<T> {
  const base = (import.meta.env.VITE_API_ORIGIN || "").replace(/\/$/, "");
  const headers: Record<string, string> = { ...(opts.headers || {}) };
  const token = getToken();

  if (opts.auth !== false && token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let body = opts.body;

  if (
    body !== undefined &&
    typeof body !== "string" &&
    !(body instanceof FormData)
  ) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }

  const response = await fetch(`${base}${path}`, {
    method: opts.method || "GET",
    headers,
    body,
  });

  const text = await response.text();
  let data: any = null;

  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const message =
      data?.error?.message ||
      (typeof data?.detail === "string" ? data.detail : data?.message) ||
      `Request failed (${response.status})`;

    const error: any = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data as T;
}

export function inr(value: number | string | null | undefined): string {
  const amount = Number(value || 0);
  return `Rs ${amount.toLocaleString("en-IN")}`;
}
