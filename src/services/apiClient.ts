import { FILE_API_URL } from '../config';
import { fetchWithTimeout, getAuthHeaders } from '../utils/fetchWithTimeout';

export class ApiError extends Error {
  status: number;
  data: unknown;
  retryAfter?: number;

  constructor(message: string, status: number, data: unknown = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

export interface ApiRequestOptions {
  token?: string | null;
  timeout?: number;
  headers?: Record<string, string>;
  baseUrl?: string;
  useLocalStorageToken?: boolean;
  signal?: AbortSignal;
}

/**
 * Sessiooni aegumise teavitaja.
 *
 * Backend hoiab sessioone MÄLUS (`server/auth.py`), seega iga restart (nt deploy)
 * tapab kõik sessioonid. `UserContext` küsib `verify-token`-it iga 5 minuti järel,
 * mis tähendas, et kuni viis minutit kukkusid kõik tegevused oma valdkonna
 * veateatega ("Salvestamine ebaõnnestus") ja kasutaja otsis viga valest kohast.
 *
 * Siin toidame sama mehhanismi kohe, kui server ütleb 401. UserContext registreerib
 * käsitleja; ilma selleta on see no-op (nt testides ja tööriistades).
 */
type SessionExpiredHandler = () => void;

let sessionExpiredHandler: SessionExpiredHandler | null = null;

export function setSessionExpiredHandler(handler: SessionExpiredHandler | null): void {
  sessionExpiredHandler = handler;
}

/**
 * Konfi commiti tõrke teavitaja (D19-01). Server lisab päise
 * `X-Vutt-Git-Committed: false`, kui muudatus jõudis kettale, aga git-ajalukku
 * mitte (`server/config_commit_report.py`). `FeedbackProvider` registreerib
 * hoiatuse; ilma selleta no-op.
 */
type GitCommitFailedHandler = () => void;

let gitCommitFailedHandler: GitCommitFailedHandler | null = null;

export function setGitCommitFailedHandler(handler: GitCommitFailedHandler | null): void {
  gitCommitFailedHandler = handler;
}


function getStoredToken(): string | null {
  if (typeof localStorage === 'undefined') return null;
  return localStorage.getItem('vutt_token');
}

function buildUrl(path: string, baseUrl = FILE_API_URL): string {
  if (/^https?:\/\//.test(path)) return path;
  if (path.startsWith(baseUrl)) return path;
  const normalizedBase = baseUrl.endsWith('/') ? baseUrl.slice(0, -1) : baseUrl;
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${normalizedBase}${normalizedPath}`;
}

async function parseJsonSafe(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function getErrorMessage(data: unknown, fallback: string): string {
  if (data && typeof data === 'object') {
    const obj = data as { detail?: unknown; message?: unknown; error?: unknown };
    const msg = obj.detail ?? obj.message ?? obj.error;
    if (typeof msg === 'string' && msg) return msg;
  }
  if (typeof data === 'string' && data) return data;
  return fallback;
}

/** Serveri veateade (`detail`/`message`/`error`), kui viga tuli vastusest; muidu `fallback`. */
export function apiErrorMessage(e: unknown, fallback: string): string {
  return e instanceof ApiError ? getErrorMessage(e.data, fallback) : fallback;
}

async function apiRequest<T>(
  method: string,
  path: string,
  body?: unknown,
  options: ApiRequestOptions = {}
): Promise<T> {
  const token = options.token ?? (options.useLocalStorageToken ? getStoredToken() : null);
  const headers: Record<string, string> = {
    ...getAuthHeaders(token),
    ...options.headers,
  };

  let requestBody: BodyInit | undefined;
  if (body !== undefined) {
    const isBodyInit = body instanceof FormData
      || body instanceof URLSearchParams
      || body instanceof Blob
      || typeof body === 'string';

    if (isBodyInit) {
      requestBody = body as BodyInit;
    } else {
      headers['Content-Type'] = headers['Content-Type'] ?? 'application/json';
      requestBody = headers['Content-Type'] === 'application/json'
        ? JSON.stringify(body)
        : body as BodyInit;
    }
  }

  const response = await fetchWithTimeout(buildUrl(path, options.baseUrl), {
    method,
    headers,
    body: requestBody,
    timeout: options.timeout,
    signal: options.signal,
  });

  // 401 KAASA ANTUD tokeniga = sessioon on surnud (mitte "ligipääs puudub").
  // Ilma tokenita 401 on tavaline anonüümne keeld ja login'i vale parool käib
  // hoopis fetchWithTimeout'iga otse — kumbagi ei tohi sessiooni aegumiseks lugeda.
  if (response.status === 401 && token) {
    sessionExpiredHandler?.();
  }

  if (response.headers?.get('X-Vutt-Git-Committed') === 'false') {
    gitCommitFailedHandler?.();
  }

  const data = await parseJsonSafe(response);
  if (!response.ok) {
    const error = new ApiError(getErrorMessage(data, `HTTP ${response.status}`), response.status, data);
    const retry = response.headers.get('Retry-After');
    if (retry) error.retryAfter = /^\d+$/.test(retry) ? Number(retry) : Math.max(1, (Date.parse(retry) - Date.now()) / 1000);
    throw error;
  }

  return data as T;
}

export function apiGet<T>(path: string, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('GET', path, undefined, options);
}

export function apiPost<T>(path: string, body: unknown = {}, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('POST', path, body, options);
}

export function apiPatch<T>(path: string, body: unknown = {}, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('PATCH', path, body, options);
}

export function apiPut<T>(path: string, body: unknown = {}, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('PUT', path, body, options);
}

export function apiDelete<T>(path: string, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('DELETE', path, undefined, options);
}

/** DELETE kehaga — vajalik, kui kustutatav on loend, mitte tee osa (#354). */
export function apiDeleteWithBody<T>(path: string, body: unknown, options?: ApiRequestOptions): Promise<T> {
  return apiRequest<T>('DELETE', path, body, options);
}
