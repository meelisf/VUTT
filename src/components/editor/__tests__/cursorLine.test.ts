import { describe, it, expect } from 'vitest';
import { EditorSelection, EditorState } from '@codemirror/state';
import { cursorLineNumber } from '../cursorLine';

const doc = 'üks\nkaks\nkolm';
// Rea algused: üks = 0, kaks = 4, kolm = 9
const st = (anchor: number, head = anchor) =>
  EditorState.create({ doc, selection: EditorSelection.single(anchor, head) });

describe('cursorLineNumber (#897)', () => {
  it('tühi valik → pea rida', () => {
    expect(cursorLineNumber(st(5))).toBe(2);
    expect(cursorLineNumber(st(4))).toBe(2); // kursor rea alguses on selle rea peal
  });

  it('rea valik lõpeb järgmise rea alguses → valitud rida, mitte järgmine', () => {
    expect(cursorLineNumber(st(4, 9))).toBe(2);
  });

  it('valik lõpeb rea keskel → pea rida', () => {
    expect(cursorLineNumber(st(4, 11))).toBe(3);
  });

  it('ülespoole valik rea alguseni → pea rida', () => {
    expect(cursorLineNumber(st(9, 4))).toBe(2);
  });

  it('valik 1. rea alguseni ülespoole jääb 1. reale', () => {
    expect(cursorLineNumber(st(4, 0))).toBe(1);
  });
});
