/**
 * Joonlaua olek (#897). Lüliti `localStorage`-is; asukoht ainult seansi mälus.
 * Kõrgus (keskpunkt) on ühine kõigile lehtedele; kalle on lehe kaupa, sest
 * poolitatud topeltlehtedel on pooltel sageli vastassuunaline kallak — uus leht
 * algab kaldeta, tagasi minnes on lehe oma kalle alles.
 */
import { useSyncExternalStore } from 'react';
import { shift, type Ruler } from './rulerGeometry';

const TOGGLE_KEY = 'vutt_ruler';

function readToggle(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(TOGGLE_KEY) === '1';
  } catch {
    return false;
  }
}

let toggle = readToggle();
let mid: number | null = null;
const tilts = new Map<string, number>();
let version = 0;
const listeners = new Set<() => void>();
const emit = () => { version++; listeners.forEach(l => l()); };
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export function setRulerToggle(v: boolean): void {
  toggle = v;
  try { localStorage.setItem(TOGGLE_KEY, v ? '1' : '0'); } catch { /* privaatne aken vms */ }
  emit();
}

export const useRulerToggle = (): [boolean, (v: boolean) => void] =>
  [useSyncExternalStore(subscribe, () => toggle), setRulerToggle];

/** Lehe joonlaud; null = asukohta pole veel seatud (esimene sisselülitus). */
export function getRuler(pageKey: string): Ruler | null {
  if (mid === null) return null;
  const d = tilts.get(pageKey) ?? 0;
  // Kaldega ots võib keskpunkti tõttu pildist välja jääda — nihuta sisse.
  return shift({ y1: mid - d / 2, y2: mid + d / 2 }, 0);
}

export function setRuler(pageKey: string, r: Ruler): void {
  mid = (r.y1 + r.y2) / 2;
  const d = r.y2 - r.y1;
  if (Math.abs(d) < 1e-6) tilts.delete(pageKey); else tilts.set(pageKey, d);
  emit();
}

/** Esimene asukoht (nähtava pildiosa keskele); hilisemaid kõnesid eiratakse. */
export function initRulerMid(y: number): void {
  if (mid !== null) return;
  mid = Math.min(1, Math.max(0, y));
  emit();
}

export function useRuler(pageKey: string): Ruler | null {
  useSyncExternalStore(subscribe, () => version);
  return getRuler(pageKey);
}

/** Ainult testidele. */
export function _resetRulerStore(): void {
  mid = null;
  tilts.clear();
  toggle = false;
  emit();
}
