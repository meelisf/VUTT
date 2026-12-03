// KATSE (spike/rea-jargimine): redaktor → pildivaataja side. Moodulitasandi pood,
// sest redaktor ja vaataja on Workspace'is õed-vennad ja katse ei tohi Workspace'i
// olekut ümber ehitada.
import { useSyncExternalStore } from 'react';
import type { EditorState } from '@codemirror/state';

export interface LineFollowSnapshot {
  /** Põhiteksti ridade (tühjad ja marginaaliaread välja) puhastatud pikkused. */
  lineLengths: number[];
  /** Kursori põhirea indeks lineLengths-is; −1 = pole. */
  cur: number;
  /** Doc-rea number (1-põhine) iga põhirea kohta — vaataja klõps → kursor. */
  docLines: number[];
  /** Kõigi doc-ridade toortekst (indeks = doc-rida − 1) — VL-kastide sidumiseks. */
  docTexts: string[];
  /** Kursori doc-rida (1-põhine); 0 = pole. */
  curDocLine: number;
}

const ENABLED_KEY = 'vutt_line_follow';
let enabled = typeof localStorage !== 'undefined' && localStorage.getItem(ENABLED_KEY) === '1';
let snap: LineFollowSnapshot = { lineLengths: [], cur: -1, docLines: [], docTexts: [], curDocLine: 0 };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach(l => l());
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export function setLineFollowEnabled(v: boolean) {
  enabled = v;
  localStorage.setItem(ENABLED_KEY, v ? '1' : '0');
  if (v && lastState) publishEditorState(lastState);
  emit();
}
export const useLineFollowEnabled = () => useSyncExternalStore(subscribe, () => enabled);
export const useLineFollowSnapshot = () => useSyncExternalStore(subscribe, () => snap);

const MARGIN_ONLY = /^(\s*<m>.*?<\/m>\s*)+$/;
let lastDoc: unknown = null;
let lastState: EditorState | null = null;
let cachedLines: { lengths: number[]; docLines: number[]; texts: string[] } = { lengths: [], docLines: [], texts: [] };

/** Kutsutakse redaktori updateListenerist. Odav, kui doc ei muutunud. */
export function publishEditorState(state: EditorState) {
  lastState = state;
  if (!enabled) return;
  if (state.doc !== lastDoc) {
    lastDoc = state.doc;
    const lengths: number[] = [], docLines: number[] = [], texts: string[] = [];
    for (let i = 1; i <= state.doc.lines; i++) {
      const s = state.doc.line(i).text.trim();
      texts.push(s);
      if (!s || MARGIN_ONLY.test(s)) continue;
      lengths.push(s.replace(/<[^>]+>/g, '').length);
      docLines.push(i);
    }
    cachedLines = { lengths, docLines, texts };
  }
  const curDoc = state.doc.lineAt(state.selection.main.head).number;
  // Viimane põhirida, mis ei ole kursorist allpool (marginaalia → tema ankrurida)
  let cur = -1;
  for (let k = 0; k < cachedLines.docLines.length && cachedLines.docLines[k] <= curDoc; k++) cur = k;
  if (cur === snap.cur && curDoc === snap.curDocLine && cachedLines.lengths === snap.lineLengths) return;
  snap = { lineLengths: cachedLines.lengths, cur, docLines: cachedLines.docLines, docTexts: cachedLines.texts, curDocLine: curDoc };
  emit();
}
