/**
 * Ülevaatuse ajamõõtmise logi (#897 katseversioon): iga otsustatud lehe aeg ja
 * kohendused brauseri localStorage'is. Kohendatud kaste server veel vastu ei võta —
 * logi hoiab need alles, et neid saaks hiljem salvestada.
 *
 * Kõik tõrked (privaatrežiim, täis mälu) neelatakse: mõõtmine ei tohi ülevaatust segada.
 */
import type { Box } from './boxEdit';

export interface TrialRecord {
  at: string;
  work_id: string;
  file: string;
  entry_id: string;
  /** Lehe kuvamisest otsuseni, sekundites. */
  seconds: number;
  rows: number;
  /** 'ok' / 'bad' saadeti serverisse; 'ok_edited' jäi kohalikuks (kohendusi ei salvestata veel). */
  decision: 'ok' | 'bad' | 'ok_edited';
  /** Kohendatud read: rea indeks kirjes → uus kast. */
  edits: Record<number, Box>;
}

const KEY = 'vutt_linebox_trial';

export function readTrialLog(): TrialRecord[] {
  try {
    const raw = localStorage.getItem(KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function appendTrialRecord(rec: TrialRecord): TrialRecord[] {
  const next = [...readTrialLog(), rec];
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* vt päis */ }
  return next;
}

export function clearTrialLog(): void {
  try { localStorage.removeItem(KEY); } catch { /* vt päis */ }
}

/** Tabeldusmärgiga tekst kleepimiseks (arvutustabel / vestlus). */
export function trialLogTsv(log: TrialRecord[]): string {
  const head = 'aeg\twork_id\tfail\tread\tkohendatud_ridu\totsus\tsekundit';
  const lines = log.map((r) => [
    r.at, r.work_id, r.file, r.rows, Object.keys(r.edits).length, r.decision, r.seconds,
  ].join('\t'));
  return [head, ...lines].join('\n');
}
