// Single network boundary for the SAM frontend. Orval's generated client calls samFetch().
// Session handling here is provisional pending the backend authentication design.
//
// The UI may be served from GitHub Pages (static), while the API always runs on the
// user's machine. The base URL is therefore runtime-configurable (localStorage),
// defaulting to the local backend.

const DEFAULT_BASE = 'http://127.0.0.1:8765/api/v1';
const STORAGE_KEY = 'sam.apiBase';

export function apiBase(): string {
  try {
    return localStorage.getItem(STORAGE_KEY)?.trim() || DEFAULT_BASE;
  } catch {
    return DEFAULT_BASE;
  }
}

export function setApiBase(value: string): void {
  const base = value.trim().replace(/\/+$/, '');
  if (base) localStorage.setItem(STORAGE_KEY, base);
}

export function resetApiBase(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage unavailable: default applies */
  }
}

export interface RequestConfig {
  url: string;
  method: 'GET' | 'PUT' | 'POST' | 'DELETE';
  params?: Record<string, unknown>;
  data?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export class SamApiError extends Error {
  constructor(
    readonly status: number,
    readonly requestUrl: string,
  ) {
    super(`SAM API error ${status} on ${requestUrl}`);
    this.name = 'SamApiError';
  }
}

function sessionHeader(): Record<string, string> {
  let id = localStorage.getItem('sam.session');
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem('sam.session', id);
  }
  return { 'X-SAM-Session': id };
}

export async function samFetch<T>(config: RequestConfig): Promise<T> {
  const query = config.params
    ? `?${new URLSearchParams(
        Object.entries(config.params).map(([key, value]) => [key, String(value)] as [string, string]),
      )}`
    : '';
  const hasBody = config.data !== undefined;
  const response = await fetch(`${apiBase()}${config.url}${query}`, {
    method: config.method,
    signal: config.signal,
    credentials: 'same-origin',
    headers: {
      ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
      'X-Request-ID': crypto.randomUUID(),
      ...sessionHeader(),
      ...config.headers,
    },
    body: hasBody ? JSON.stringify(config.data) : undefined,
  });
  if (!response.ok) throw new SamApiError(response.status, config.url);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
