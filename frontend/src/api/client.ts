const CSRF_KEY = "ironclad.csrf";

export class ApiError extends Error {
  status: number;
  code: string;
  hint: string;
  details: unknown;
  requestId: string | null;

  constructor(
    status: number,
    code: string,
    message: string,
    hint = "",
    details: unknown = null,
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.hint = hint;
    this.details = details;
    this.requestId = requestId;
  }
}

export function getCsrf(): string | null {
  return sessionStorage.getItem(CSRF_KEY);
}

export function setCsrf(token: string | null): void {
  if (token) sessionStorage.setItem(CSRF_KEY, token);
  else sessionStorage.removeItem(CSRF_KEY);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  retry?: boolean;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  const csrf = getCsrf();
  if (csrf && method !== "GET") headers["X-IRC-CSRF"] = csrf;
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "same-origin",
    signal: options.signal,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (response.status === 401) {
    setCsrf(null);
    window.dispatchEvent(new CustomEvent("ironclad:unauthorized"));
  }
  const text = await response.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    const envelope = (data as { error?: { code?: string; message?: string; hint?: string; details?: unknown; request_id?: string } } | null)?.error;
    throw new ApiError(
      response.status,
      envelope?.code ?? `HTTP_${response.status}`,
      envelope?.message ?? response.statusText,
      envelope?.hint ?? "",
      envelope?.details ?? null,
      envelope?.request_id ?? null,
    );
  }
  return data as T;
}

export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} — ${error.hint}` : error.message;
  }
  if (error instanceof Error) return error.message;
  return "Unexpected error";
}
