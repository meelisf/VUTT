/**
 * Reakastide API (#897): haldusvaate tuvastus (admin) ja kastide lugemine töölauale.
 * Server: `server/routers/line_boxes.py`; töö olek tuleb teose ühisest töö-registrist
 * (`getWorkPageOpsStatus`, `kind: "line_boxes"`).
 */
import { ApiError, ApiRequestOptions, apiGet, apiPost, apiPut } from './apiClient';

/** Lehe olek serveri koondvaates (`line_boxes.page_state`). */
export type LineBoxPageState = 'missing' | 'stale' | 'incomplete' | 'unreviewed' | 'ok' | 'bad';

export interface LineBoxPageSummary {
  state: LineBoxPageState;
  rows: number;
  boxes: number;
}

export interface LineBoxSummary {
  gemini_enabled: boolean;
  /** Võti = lehe pildifaili nimi. */
  pages: Record<string, LineBoxPageSummary>;
}

export interface LineBoxRow {
  text: string;
  doc_line: number;
  kind: 'main' | 'marg';
  /** [x0, y0, x1, y1] või null (rida jäi kastita). */
  box: [number, number, number, number] | null;
}

export interface LineBoxEntry {
  entry_id: string;
  image_sha256: string;
  model: string;
  rows: LineBoxRow[];
  complete: boolean;
  review: { state: 'ok' | 'bad' } | null;
}

export interface LineBoxRunBody {
  /** Puudub = kõik lehed. */
  pages?: string[];
  /** true = tuvasta uuesti ka lehed, millel kehtiv tulemus juba on. */
  redo?: boolean;
}

export interface LineBoxEstimate {
  pages: number;
  /** Lehed, millel pole ühtki rida (tuvastust ei tehta, ei maksa). */
  empty: number;
  estimate_eur: number;
}

export interface LineBoxReviewBody {
  file: string;
  entry_id: string;
  state: 'ok' | 'bad' | null;
}

/** Töö tulemus (`result` olekuvastuses). */
export interface LineBoxJobResult {
  done: number;
  empty: number;
  incomplete: number;
  blocked: string[];
  failed: string[];
  usage: { input: number; output: number };
}

/**
 * Käivituse/hinnangu keha. Selgesõnaline valik = kavatsus just need lehed (uuesti)
 * tuvastada → `redo: true` (ka `bad` ja mittetäielikud lehed, mida server muidu
 * vahele jätaks). Ilma valikuta ainult lehed, mis tuvastust vajavad.
 */
export function lineBoxRunBody(selected: Iterable<string>): LineBoxRunBody {
  const pages = Array.from(selected);
  return pages.length > 0 ? { pages, redo: true } : {};
}

const auth = (token: string, timeout = 15000): ApiRequestOptions => ({ token, timeout });

export function getLineBoxSummary(workId: string, token: string): Promise<LineBoxSummary> {
  // Server räsib iga lehepildi — suurel teosel võtab aega.
  return apiGet<LineBoxSummary>(`/admin/work/${workId}/line-boxes`, auth(token, 60000));
}

export function estimateLineBoxes(workId: string, token: string, body: LineBoxRunBody): Promise<LineBoxEstimate> {
  return apiPost<LineBoxEstimate>(`/admin/work/${workId}/line-boxes/estimate`, body, auth(token, 60000));
}

export function startLineBoxes(
  workId: string, token: string, body: LineBoxRunBody,
): Promise<{ status: string; total: number }> {
  return apiPost(`/admin/work/${workId}/line-boxes`, body, auth(token, 60000));
}

export function cancelLineBoxes(workId: string, token: string): Promise<{ status: string }> {
  return apiPost(`/admin/work/${workId}/line-boxes/cancel`, {}, auth(token));
}

export function reviewLineBoxes(
  workId: string, token: string, body: LineBoxReviewBody,
): Promise<{ status: string; review: { state: 'ok' | 'bad' } | null }> {
  return apiPut(`/admin/work/${workId}/line-boxes/review`, body, auth(token));
}

/** Lehe kastid töölauale. 404 (tuvastust pole) → null; muu viga visatakse edasi. */
export async function getPageLineBoxes(
  workId: string, filename: string, token: string,
): Promise<LineBoxEntry | { stale: true } | null> {
  try {
    return await apiGet<LineBoxEntry | { stale: true }>(
      `/works/${workId}/line-boxes/${encodeURIComponent(filename)}`, auth(token));
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}
