// Single network boundary for the SAM frontend. Orval's generated client calls samFetch().
// Session handling here is provisional pending the backend authentication design.

const BASE = '/api/v1';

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
  const response = await fetch(`${BASE}${config.url}${query}`, {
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
