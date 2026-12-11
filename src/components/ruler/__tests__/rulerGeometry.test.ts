import { describe, it, expect } from 'vitest';
import { HANDLE_LEFT, HANDLE_RIGHT, level, maxSlope, moveHandle, shift, yAt } from '../rulerGeometry';
import { _resetRulerStore, getRuler, initRulerMid, setRuler } from '../rulerStore';

describe('rulerGeometry', () => {
  it('yAt läbib pidemepunkte ja pikendab üle pildi', () => {
    const r = { y1: 0.4, y2: 0.5 };
    expect(yAt(r, HANDLE_LEFT)).toBeCloseTo(0.4);
    expect(yAt(r, HANDLE_RIGHT)).toBeCloseTo(0.5);
    expect(yAt(r, 0)).toBeLessThan(0.4);
    expect(yAt(r, 1)).toBeGreaterThan(0.5);
  });

  it('pideme lohistus: teise pideme punkt jääb, kalle mõlemas suunas', () => {
    const flat = { y1: 0.5, y2: 0.5 };
    const down = moveHandle(flat, 0.9, 0.1, 0.55, 0.75);
    expect(yAt(down, 0.1)).toBeCloseTo(0.5);
    expect(yAt(down, 0.9)).toBeCloseTo(0.55);
    const up = moveHandle(flat, 0.9, 0.1, 0.45, 0.75);
    expect(yAt(up, 0.9)).toBeCloseTo(0.45);
  });

  it('suurendatud pildil: nähtava osa pidemed (mitte pildi servad)', () => {
    // nähtav osa x 0.4–0.6; vasak pide 0.42, parem 0.58
    const r = moveHandle({ y1: 0.3, y2: 0.3 }, 0.58, 0.42, 0.31, 0.75);
    expect(yAt(r, 0.42)).toBeCloseTo(0.3);
    expect(yAt(r, 0.58)).toBeCloseTo(0.31);
  });

  it('kalle piiratakse pikslites ±30° (sõltub kuvasuhtest)', () => {
    const r = moveHandle({ y1: 0.5, y2: 0.5 }, 0.9, 0.1, 1, 0.75);
    expect((yAt(r, 0.9) - yAt(r, 0.1)) / 0.8).toBeCloseTo(maxSlope(0.75));
    expect(maxSlope(0.5)).toBeLessThan(maxSlope(1.5));
  });

  it('nihe hoiab keskpunkti pildil ja kalde alles', () => {
    const up = shift({ y1: 0.9, y2: 0.96 }, 0.2);
    expect((up.y1 + up.y2) / 2).toBeCloseTo(1);
    expect(up.y2 - up.y1).toBeCloseTo(0.06);
    const down = shift({ y1: 0.2, y2: 0.1 }, -0.5);
    expect((down.y1 + down.y2) / 2).toBeCloseTo(0);
  });

  it('level võtab kalde maha ja hoiab keskpunkti', () => {
    expect(level({ y1: 0.4, y2: 0.6 })).toEqual({ y1: 0.5, y2: 0.5 });
  });
});

describe('rulerStore', () => {
  it('kõrgus on ühine, kalle lehe kaupa; uus leht algab kaldeta', () => {
    _resetRulerStore();
    expect(getRuler('a.jpg')).toBeNull();
    initRulerMid(0.3);
    setRuler('a.jpg', { y1: 0.3, y2: 0.36 });
    const b = getRuler('b.jpg')!;
    expect(b.y1).toBeCloseTo(0.33);
    expect(b.y2).toBeCloseTo(0.33);
    setRuler('b.jpg', { y1: 0.5, y2: 0.44 });     // vastassuunaline kalle
    const a = getRuler('a.jpg')!;
    expect(a.y2 - a.y1).toBeCloseTo(0.06);         // a kalle alles
    expect((a.y1 + a.y2) / 2).toBeCloseTo(0.47);   // kõrgus järgib viimast
  });

  it('initRulerMid ei kirjuta olemasolevat üle', () => {
    _resetRulerStore();
    initRulerMid(0.2);
    initRulerMid(0.8);
    expect(getRuler('x')!.y1).toBeCloseTo(0.2);
  });
});
