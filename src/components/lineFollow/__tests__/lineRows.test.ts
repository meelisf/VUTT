import { describe, expect, it } from 'vitest';
import cases from '../../../../tests/fixtures/line_rows_cases.json';
import { editorRows } from '../lineRows';

// Sama fixture mis tests/test_line_rows.py — Pythoni ja TS-i reegel peavad kattuma.
describe('editorRows', () => {
  for (const c of cases) {
    it(c.name, () => {
      const r = editorRows(c.text.replace(/\r/g, '').split('\n'));
      expect(r.texts).toEqual(c.rows.map((x) => x.text));
      expect(r.docLine).toEqual(c.rows.map((x) => x.doc_line));
      expect(r.marg).toEqual(c.rows.map((x) => x.kind === 'marg'));
    });
  }
});
