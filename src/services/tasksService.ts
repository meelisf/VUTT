import { FILE_API_URL } from '../config';
import { apiDelete, apiGet, apiPatch, apiPost } from './apiClient';

/** Ülesanded (#957, ADR 0095). Õigused ja nähtavuse otsustab server; `can` on tema vastus. */

export interface TaskUser { username: string; name: string }

export type TaskTarget =
  | { kind: 'work' | 'page'; hidden: true }
  | { kind: 'person'; person_id: string; label: string; missing: boolean; hidden?: undefined }
  | { kind: 'work'; work_id: string; label: string; missing: boolean; hidden?: undefined }
  | { kind: 'page'; work_id: string; stem: string; page: number | null; label: string; missing: boolean; hidden?: undefined };

export type TaskTargetInput =
  | { kind: 'person'; person_id: string }
  | { kind: 'work'; work_id: string }
  | { kind: 'page'; work_id: string; stem: string };

export interface Task {
  id: string;
  text: string;
  private: boolean;
  check_kind: 'duplicate' | null;
  source: string;
  status: 'open' | 'done' | 'kept';
  created_by: TaskUser;
  /** Sekundid (Unix). */
  created_at: number;
  assignee: TaskUser | null;
  closed_by: TaskUser | null;
  closed_at: number | null;
  /** Kasutaja tekst või süsteemi kood `merged`. */
  reason: string | null;
  targets: TaskTarget[];
  can: { edit: boolean; delete: boolean; claim: boolean; release: boolean; publish: boolean };
}

export interface TaskCounts { mine: number; shared: number; closed: number }

export interface NewTask { text: string; private: boolean; targets?: TaskTargetInput[] }

const BASE = `${FILE_API_URL}/tasks`;
const CHANGED = 'vutt:tasks-changed';
type Token = string | null;

/** Teatab menüüle ja teistele vaadetele, et arvud muutusid. */
const changed = <T>(value: T): T => {
  inflight.clear(); // enne muudatust alanud päring tooks vana seisu
  window.dispatchEvent(new CustomEvent(CHANGED));
  return value;
};

export function onTasksChanged(handler: () => void): () => void {
  window.addEventListener(CHANGED, handler);
  return () => window.removeEventListener(CHANGED, handler);
}

export const listTasks = async (token: Token, closed = false): Promise<Task[]> =>
  (await apiGet<{ tasks: Task[] }>(`${BASE}?closed=${closed}`, { token })).tasks;

export const getTask = (token: Token, id: string) =>
  apiGet<Task>(`${BASE}/${encodeURIComponent(id)}`, { token });

export type TaskScope = { person_id: string } | { work_id: string };
export interface ScopedTasks { tasks: Task[]; can_add: boolean }

/** Pooleli päringud: töölaua laia ja mobiilivaate ikoon on korraga DOM-is, päring on üks. */
const inflight = new Map<string, Promise<ScopedTasks>>();

export function listTasksFor(token: Token, scope: TaskScope): Promise<ScopedTasks> {
  const url = `${BASE}?${new URLSearchParams(scope as Record<string, string>)}`;
  const key = `${token}|${url}`;
  const running = inflight.get(key);
  if (running) return running;
  const request = apiGet<ScopedTasks>(url, { token });
  inflight.set(key, request);
  const done = () => { if (inflight.get(key) === request) inflight.delete(key); };
  request.then(done, done);
  return request;
}

export const getTaskCounts = (token: Token) =>
  apiGet<TaskCounts>(`${BASE}/counts`, { token, timeout: 5000 });

const post = async (token: Token, path: string, body: unknown = {}): Promise<Task> =>
  changed(await apiPost<Task>(`${BASE}${path}`, body, { token }));

export const createTask = (token: Token, data: NewTask) => post(token, '', data);
export const claimTask = (token: Token, id: string) => post(token, `/${id}/claim`);
export const releaseTask = (token: Token, id: string) => post(token, `/${id}/release`);
export const reopenTask = (token: Token, id: string) => post(token, `/${id}/reopen`);
export const closeTask = (token: Token, id: string, status: 'done' | 'kept', reason?: string) =>
  post(token, `/${id}/close`, { status, reason });

export const updateTask = async (token: Token, id: string, data: { text?: string; private?: false }) =>
  changed(await apiPatch<Task>(`${BASE}/${id}`, data, { token }));

export const deleteTask = async (token: Token, id: string) =>
  changed(await apiDelete<unknown>(`${BASE}/${id}`, { token }));
