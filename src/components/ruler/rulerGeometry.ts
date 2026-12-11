/**
 * Joonlaua geomeetria (#897, spekk `2026-12-11-joonlaud-ja-aktiivne-rida-design.md`).
 * Koordinaadid on normaliseeritud pildi suhtes [0, 1]. Joonlaud = sirge, mis läbib
 * ankrupunkte (HANDLE_LEFT, y1) ja (HANDLE_RIGHT, y2) ning ulatub üle kogu pildi laiuse.
 * Ankrud on ainult esitusviis; nähtavad pidemed paigutab vaataja (vt `moveHandle`).
 */
export interface Ruler { y1: number; y2: number }

/** Ankrute x-asukoht (esitusviis). */
export const HANDLE_LEFT = 0.04;
export const HANDLE_RIGHT = 0.96;
/** Suurim kalle kraadides (mõlemas suunas). */
export const MAX_TILT_DEG = 30;

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/** Joone y antud x juures (x võib olla ka pidemetest väljas). */
export function yAt(r: Ruler, x: number): number {
  return r.y1 + (r.y2 - r.y1) * (x - HANDLE_LEFT) / (HANDLE_RIGHT - HANDLE_LEFT);
}

/** Suurim lubatud tõus (normaliseeritud dy/dx), et kalle PIKSLITES jääks ±MAX_TILT_DEG piiresse. */
export function maxSlope(aspect: number): number {
  return Math.tan(MAX_TILT_DEG * Math.PI / 180) * aspect;
}

/**
 * Pideme lohistus. Pidemed EI ole kinnitatud pildi servadesse: suurendatud pildil
 * paigutab vaataja need nähtava osa servadesse (`handleX`, `otherX`). Teise pideme
 * punkt jääb paigale, joon pööratakse selle ümber; tõus piiratakse ±MAX_TILT_DEG-ga.
 */
export function moveHandle(r: Ruler, handleX: number, otherX: number, y: number, aspect: number): Ruler {
  const yo = yAt(r, otherX);
  const lim = maxSlope(aspect);
  const s = Math.min(lim, Math.max(-lim, (clamp01(y) - yo) / (handleX - otherX)));
  return { y1: yo + s * (HANDLE_LEFT - otherX), y2: yo + s * (HANDLE_RIGHT - otherX) };
}

/** Terve joone nihe; keskpunkt jääb pildile (kalle säilib). */
export function shift(r: Ruler, dy: number): Ruler {
  const mid = (r.y1 + r.y2) / 2;
  const d = Math.min(1 - mid, Math.max(-mid, dy));
  return { y1: r.y1 + d, y2: r.y2 + d };
}

/** Kalle maha, kõrgus (keskpunkt) jääb. */
export function level(r: Ruler): Ruler {
  const mid = (r.y1 + r.y2) / 2;
  return { y1: mid, y2: mid };
}
