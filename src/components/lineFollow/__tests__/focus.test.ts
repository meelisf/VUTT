import { describe, it, expect } from 'vitest';
import { activeBox, focusOffset } from '../focus';
import type { LineBoxEntry } from '../../../services/lineBoxApi';

const container = { w: 1000, h: 800 };
const img = { w: 600, h: 800 };

describe('focusOffset', () => {
  it('vöö vaates ja 0,38 kõrgusel → nihe 0', () => {
    // scale 1, pos 0: pildi keskpunkt = konteineri keskpunkt; cy=0.38 → ekraanil 0.38·h
    const band: [number, number, number, number] = [0.2, 0.37, 0.8, 0.39];
    expect(focusOffset({ band, img, container, scale: 1, pos: { x: 0, y: 0 } })).toEqual({ x: 0, y: 0 });
  });

  it('vöö allpool → y nii, et keskpunkt on 0,38 kõrgusel', () => {
    const band: [number, number, number, number] = [0.2, 0.89, 0.8, 0.91];
    const r = focusOffset({ band, img, container, scale: 1.5, pos: { x: 0, y: 100 } });
    // ekraani y = H/2 + (cy − 0,5)·h·s + pos.y
    const screenY = container.h / 2 + (0.9 - 0.5) * img.h * 1.5 + r.y;
    expect(screenY).toBeCloseTo(0.38 * container.h);
    expect(r.x).toBe(0);
  });

  it('topeltleht, suurendus 2, vöö paremas veerus → parem serv + varu vaates', () => {
    const wide = { w: 1000, h: 700 };
    const band: [number, number, number, number] = [0.55, 0.4, 0.95, 0.42];
    const r = focusOffset({ band, img: wide, container, scale: 2, pos: { x: 0, y: 0 } });
    const right = container.w / 2 + (0.95 - 0.5) * wide.w * 2 + r.x;
    const left = container.w / 2 + (0.55 - 0.5) * wide.w * 2 + r.x;
    // vöö laius 800 px ≤ 1000 → minimaalne nihe: parem serv täpselt varu kaugusel
    expect(right).toBeCloseTo(container.w - 0.04 * container.w);
    expect(left).toBeGreaterThanOrEqual(0.04 * container.w - 1e-9);
  });

  it('vöö laiem kui vaade → vasak serv 4 % kaugusele', () => {
    const band: [number, number, number, number] = [0.05, 0.4, 0.95, 0.42];
    const r = focusOffset({ band, img, container, scale: 3, pos: { x: 0, y: 0 } });
    const left = container.w / 2 + (0.05 - 0.5) * img.w * 3 + r.x;
    expect(left).toBeCloseTo(0.04 * container.w);
  });
});

const entry = (rows: { text: string; box: [number, number, number, number] | null }[]): LineBoxEntry => ({
  entry_id: 'e1', image_sha256: 'x', model: 'm', complete: true, review: null,
  rows: rows.map((r, i) => ({ ...r, doc_line: i + 1, kind: 'main' as const })),
});

describe('activeBox', () => {
  it('põhitekst eelistatud marginaaliale samal doc-real', () => {
    const e = entry([
      { text: 'Nota marginalis', box: [0.0, 0.1, 0.1, 0.12] },
      { text: 'Prima linea textus principalis', box: [0.2, 0.1, 0.9, 0.12] },
    ]);
    const docTexts = ['<m>Nota marginalis</m>Prima linea textus principalis'];
    expect(activeBox(e, docTexts, 1)).toEqual({ box: [0.2, 0.1, 0.9, 0.12], rowNumber: 1 });
  });

  it('ainult marginaalia vaste → marginaalia kast', () => {
    const e = entry([{ text: 'Nota marginalis', box: [0.0, 0.1, 0.1, 0.12] }]);
    expect(activeBox(e, ['<m>Nota marginalis</m>Textus sine pari'], 1)).toEqual({ box: [0.0, 0.1, 0.1, 0.12], rowNumber: 1 });
  });

  it('vasteta rida või kastita rida → null', () => {
    const e = entry([{ text: 'Prima linea', box: null }, { text: 'Secunda linea', box: [0, 0.2, 1, 0.22] }]);
    expect(activeBox(e, ['Prima linea', 'Secunda linea', 'Aliud omnino'], 1)).toBeNull();
    expect(activeBox(e, ['Prima linea', 'Secunda linea', 'Aliud omnino'], 3)).toBeNull();
    expect(activeBox(e, ['Prima linea', 'Secunda linea'], 2)).toEqual({ box: [0, 0.2, 1, 0.22], rowNumber: 2 });
  });

  it('rowNumber = redaktori rea number, mitte mudelirea indeks', () => {
    // Mudelil on marginaaliarida eespool → mudeliindeks 2, aga kursor on redaktori real 1.
    const e = entry([
      { text: 'Nota marginalis', box: [0.0, 0.1, 0.1, 0.12] },
      { text: 'Prima linea textus principalis', box: [0.2, 0.1, 0.9, 0.12] },
      { text: 'Secunda linea textus', box: [0.2, 0.2, 0.9, 0.22] },
    ]);
    const docTexts = ['<m>Nota marginalis</m>Prima linea textus principalis', 'Secunda linea textus'];
    expect(activeBox(e, docTexts, 2)?.rowNumber).toBe(2);
  });
});
