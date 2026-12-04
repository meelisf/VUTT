/**
 * Redaktor → pildivaataja side rea järgimiseks (#897). Moodulitasandi pood
 * (`useSyncExternalStore`), sest redaktor ja vaataja on Workspace'is õed-vennad.
 * Lehevahetus ei monteeri redaktorit maha (ADR 0010) — uus doc tuleb pageSwap-
 * tehingust `docChanged`-ina sama tee kaudu.
 */
import { cursorLineNumber } from '../editor/cursorLine';
import { useSyncExternalStore } from 'react';
import type { EditorState } from '@codemirror/state';

export interface LineFollowSnapshot {
  /** Kõigi doc-ridade toortekst (indeks = doc-rida − 1). */
  docTexts: string[];
  /** Kursori doc-rida (1-põhine); 0 = pole. */
  curDocLine: number;
}

const TOGGLE_KEY = 'vutt_line_follow';

function readToggle(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(TOGGLE_KEY) === '1';
  } catch {
    return false;
  }
}

let toggle = readToggle();
let snap: LineFollowSnapshot = { docTexts: [], curDocLine: 0 };
let lastState: EditorState | null = null;
let lastDoc: unknown = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach(l => l());
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/**
 * Kutsutakse redaktori updateListenerist (ja kohe pärast vaate loomist).
 * Lüliti väljas → ainult jätab oleku meelde (vaataja ei renderdu iga klahvivajutusega).
 */
export function publishEditorState(state: EditorState): void {
  lastState = state;
  if (!toggle) return;
  let docTexts = snap.docTexts;
  if (state.doc !== lastDoc) {
    lastDoc = state.doc;
    docTexts = [];
    for (let i = 1; i <= state.doc.lines; i++) docTexts.push(state.doc.line(i).text);
  }
  const curDocLine = cursorLineNumber(state);
  if (docTexts === snap.docTexts && curDocLine === snap.curDocLine) return;
  snap = { docTexts, curDocLine };
  emit();
}

export function setLineFollowToggle(v: boolean): void {
  toggle = v;
  try { localStorage.setItem(TOGGLE_KEY, v ? '1' : '0'); } catch { /* privaatne aken vms */ }
  if (v && lastState) publishEditorState(lastState);
  emit();
}

export const getLineFollowSnapshot = (): LineFollowSnapshot => snap;

export const useLineFollowSnapshot = (): LineFollowSnapshot =>
  useSyncExternalStore(subscribe, getLineFollowSnapshot);

export const useLineFollowToggle = (): [boolean, (v: boolean) => void] =>
  [useSyncExternalStore(subscribe, () => toggle), setLineFollowToggle];
