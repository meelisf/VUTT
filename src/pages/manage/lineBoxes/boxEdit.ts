/**
 * Reakastide kohendamise puhas loogika (#897 katseversioon). Koordinaadid on
 * normaliseeritud [0, 1] pildi suhtes, kast `[x0, y0, x1, y1]`.
 */
export type Box = [number, number, number, number];

/** Väikseim lubatud kasti mõõt (normaliseeritud) — pidemed ei tohi kasti nulliks tõmmata. */
export const MIN_SIZE = 0.004;

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/**
 * Nurga lohistus: `corner` 'tl' liigutab (x0, y0), 'br' liigutab (x1, y1).
 * Vastasnurk jääb paigale; nurk ei ületa vastasnurka (MIN_SIZE vahe).
 */
export function moveCorner(box: Box, corner: 'tl' | 'br', x: number, y: number): Box {
  const [x0, y0, x1, y1] = box;
  if (corner === 'tl') {
    return [Math.min(clamp01(x), x1 - MIN_SIZE), Math.min(clamp01(y), y1 - MIN_SIZE), x1, y1];
  }
  return [x0, y0, Math.max(clamp01(x), x0 + MIN_SIZE), Math.max(clamp01(y), y0 + MIN_SIZE)];
}

/**
 * Klõpsu all olev rida. Kastid kattuvad (kurrent, marginaalia), seepärast valitakse
 * punkti sisaldavatest VÄIKSEIM; kui valitud rida on juba nende seas, siis järgmine
 * (korduv klõps samas kohas käib kattuvad kastid läbi). Tagastab rea indeksi või null.
 */
export function pickRowAt(
  boxes: (Box | null)[], x: number, y: number, current: number | null,
): number | null {
  const hits = boxes
    .map((b, i) => ({ b, i }))
    .filter((h): h is { b: Box; i: number } =>
      !!h.b && x >= h.b[0] && x <= h.b[2] && y >= h.b[1] && y <= h.b[3])
    .sort((a, b) => area(a.b) - area(b.b) || a.i - b.i)
    .map((h) => h.i);
  if (hits.length === 0) return null;
  const at = current === null ? -1 : hits.indexOf(current);
  return at === -1 ? hits[0] : hits[(at + 1) % hits.length];
}

function area(b: Box): number {
  return (b[2] - b[0]) * (b[3] - b[1]);
}
