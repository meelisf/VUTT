import { describe, it, expect } from 'vitest';
import { matchLines } from '../matchLines';

describe('matchLines', () => {
  it('identsed read → identiteetkaart', () => {
    const rows = ['Prima linea textus', 'Secunda linea textus', 'Tertia linea'];
    expect(matchLines(rows, rows)).toEqual([0, 1, 2]);
  });

  it('marginaalia rida redaktoris ilma mudelireata → −1', () => {
    const editor = ['Prima linea textus', 'Nota marg.', 'Secunda linea textus'];
    const model = ['Prima linea textus', 'Secunda linea textus'];
    expect(matchLines(editor, model)).toEqual([0, -1, 1]);
  });

  it('OCR-parandus (1 täht erinev) seob ikka', () => {
    const editor = ['Disputatio de iure naturae', 'praeside Laurentio Ludenio'];
    const model = ['Disputatio de iure naturae', 'praeside Laurentio Lndenio'];
    expect(matchLines(editor, model)).toEqual([0, 1]);
  });
});
