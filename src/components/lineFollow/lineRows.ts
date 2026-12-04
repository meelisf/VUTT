// Ridade reegel (peab kattuma server/line_rows.py-ga; ühine fixture
// tests/fixtures/line_rows_cases.json): põhitekst = rida ilma <m>-plokkideta,
// siis märgendid maha; seejärel iga <m> ploki sisu eraldi reana.

const M_RE = /<m>([\s\S]*?)<\/m>/g;
const TAG_RE = /<[^>]+>/g;

const clean = (s: string): string => s.replace(TAG_RE, '').replace(/\s+/g, ' ').trim();

export interface EditorRows {
  texts: string[];
  docLine: number[];
  marg: boolean[];
}

export function editorRows(docTexts: string[]): EditorRows {
  const texts: string[] = [];
  const docLine: number[] = [];
  const marg: boolean[] = [];
  docTexts.forEach((raw, i) => {
    const n = i + 1;
    const main = clean(raw.replace(M_RE, ''));
    if (main) {
      texts.push(main);
      docLine.push(n);
      marg.push(false);
    }
    for (const m of raw.matchAll(M_RE)) {
      const t = clean(m[1]);
      if (t) {
        texts.push(t);
        docLine.push(n);
        marg.push(true);
      }
    }
  });
  return { texts, docLine, marg };
}
