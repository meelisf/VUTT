/**
 * Rea järgimise puhas loogika (#897): kursori rea kast ja vaate fookusnihe.
 */
import type { LineBoxEntry } from '../../services/lineBoxApi';
import { editorRows, type EditorRows } from './lineRows';
import { matchLines, type Box } from './matchLines';

export type { Box };

// Ühe kirje vahemälu: sidumine (DP) muutub ainult doc-i või kirje muutusel,
// kursori liikumine kasutab sama tulemust.
let memo: { entry: LineBoxEntry; docTexts: string[]; rows: EditorRows; map: number[] } | null = null;

function mapping(entry: LineBoxEntry, docTexts: string[]) {
  if (memo && memo.entry === entry && memo.docTexts === docTexts) return memo;
  const rows = editorRows(docTexts);
  const map = matchLines(rows.texts, entry.rows.map(r => r.text));
  memo = { entry, docTexts, rows, map };
  return memo;
}

/**
 * Kursori doc-rea kast: põhitekst eelistatud, siis marginaalia. `rowNumber` on
 * kursori REDAKTORI rea number (1-põhine, sama mis redaktori reanumbrite veerus),
 * mitte mudelirea indeks. Vasteta või kastita rida → null (vööd ei ole).
 */
export function activeBox(
  entry: LineBoxEntry, docTexts: string[], curDocLine: number,
): { box: Box; rowNumber: number } | null {
  if (curDocLine <= 0) return null;
  const { rows, map } = mapping(entry, docTexts);
  let best = -1;
  rows.docLine.forEach((dl, k) => {
    if (dl !== curDocLine || map[k] < 0) return;
    if (best < 0 || (rows.marg[best] && !rows.marg[k])) best = k;
  });
  if (best < 0) return null;
  const modelIdx = map[best];
  const box = entry.rows[modelIdx]?.box;
  return box ? { box, rowNumber: curDocLine } : null;
}

/** Vöö keskpunkt läheb konteineri kõrgusest sellele osale (ülemine kolmandik). */
const FOCUS_Y = 0.38;
/** Horisontaalne varu konteineri laiuse osana. */
const MARGIN_X = 0.04;

/**
 * Uus nihe (translate px), mis toob vöö vaatesse. Geomeetria nagu ImageViewer'is:
 * pilt on konteineris keskel, `translate(pos) scale(scale)` keskpunkti ümber;
 * `img` = pildi paigutusmõõt ilma suurenduseta. Suurendust ei muudeta.
 */
export function focusOffset(params: {
  band: Box; img: { w: number; h: number }; container: { w: number; h: number };
  scale: number; pos: { x: number; y: number };
}): { x: number; y: number } {
  const { band, img, container, scale, pos } = params;
  const [x0, y0, x1, y1] = band;
  const cy = (y0 + y1) / 2;
  const y = (FOCUS_Y - 0.5) * container.h - (cy - 0.5) * img.h * scale;

  const m = MARGIN_X * container.w;
  const left = container.w / 2 + (x0 - 0.5) * img.w * scale + pos.x;
  const right = container.w / 2 + (x1 - 0.5) * img.w * scale + pos.x;
  let dx = 0;
  if ((x1 - x0) * img.w * scale <= container.w) {
    // Mahub: minimaalne nihe; kui varuga ei mahu, võidab rea algus
    if (right > container.w - m) dx = container.w - m - right;
    if (left + dx < m) dx = m - left;
  } else {
    // Laiem kui vaade: rea algus vasaku serva lähedale (lugemine algab sealt)
    dx = m - left;
  }
  return { x: pos.x + dx, y };
}
