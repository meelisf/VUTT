// KATSE (spike/rea-jargimine): VL-mudeli (Gemini) eelarvutatud reakastid.
// Andmed on AINULT dev-serveris (`rea-joondus.local/gemini.json` repo juures,
// .git/info/exclude) — build ei võta seda kaasa, sest sees on tootmistekst.

/** [x0, y0, x1, y1], 0–1 pildi suhtes. */
export type Box = [number, number, number, number];

interface PageBoxes { model: string; lines: string[]; boxes: (Box | null)[] }

/** Võrreldavad allikad (to_viewer.py väljundid); puuduv fail = tühi. */
export const VLM_SOURCES = ['partii', 'gemini', 'trukk-std', 'trukk-native', 'alus-std', 'alus-native'] as const;
export type VlmSource = typeof VLM_SOURCES[number];

const SOURCE_KEY = 'vutt_line_follow_src';
export function getVlmSource(): VlmSource {
  const v = localStorage.getItem(SOURCE_KEY);
  return (VLM_SOURCES as readonly string[]).includes(v ?? '') ? (v as VlmSource) : 'partii';
}
export function setVlmSource(v: VlmSource) { localStorage.setItem(SOURCE_KEY, v); }

const cache = new Map<VlmSource, Promise<Record<string, PageBoxes>>>();

export function loadVlmBoxes(source: VlmSource): Promise<Record<string, PageBoxes>> {
  if (!import.meta.env.DEV) return Promise.resolve({});
  let p = cache.get(source);
  if (!p) {
    p = fetch(`/rea-joondus.local/${source}.json`)
      .then(r => (r.ok ? r.json() : {}))
      .catch(() => ({}));
    cache.set(source, p);
  }
  return p;
}

export function pageKey(workId: string | undefined, pageNum: number | undefined) {
  return workId && pageNum != null ? `${workId}/${pageNum}` : null;
}

// Võrdlusvorm: märgendid, poolitusmärgid ja tühikud maha, väiketähed
const norm = (s: string) =>
  s.replace(/<[^>]+>/g, '').replace(/[¬\-=⸗]/g, '').replace(/\s+/g, '').toLowerCase();

function bigrams(s: string) {
  const m = new Map<string, number>();
  for (let i = 0; i < s.length - 1; i++) { const b = s.slice(i, i + 2); m.set(b, (m.get(b) ?? 0) + 1); }
  return m;
}

/** Dice'i kordaja tähepaaridel, 0–1. */
function similarity(a: string, b: string) {
  if (a === b) return 1;
  if (a.length < 2 || b.length < 2) return 0;
  const A = bigrams(a), B = bigrams(b);
  let inter = 0;
  A.forEach((n, k) => { inter += Math.min(n, B.get(k) ?? 0); });
  return (2 * inter) / (a.length - 1 + b.length - 1);
}

const MIN_SIM = 0.5;

/**
 * Seob redaktori read mudeli ridadega teksti järgi (järjestust säilitav DP,
 * vahelejätt lubatud). Tagastab iga redaktori rea kohta mudeli rea indeksi või −1.
 * Teksti järgi, mitte järjekorra järgi: redaktoris on marginaalia ja tühjad read
 * teisiti kui mudelile antud loendis.
 */
export function matchLines(editor: string[], model: string[]): number[] {
  const E = editor.map(norm), M = model.map(norm);
  const n = E.length, m = M.length;
  // score[i][j] = parim summa esimeste i redaktori ja j mudeli rea peal
  const score = Array.from({ length: n + 1 }, () => new Float64Array(m + 1));
  const sim = (i: number, j: number) => (E[i] && M[j] ? similarity(E[i], M[j]) : 0);
  for (let i = 1; i <= n; i++) {
    for (let j = 1; j <= m; j++) {
      const s = sim(i - 1, j - 1);
      score[i][j] = Math.max(score[i - 1][j], score[i][j - 1], s >= MIN_SIM ? score[i - 1][j - 1] + s : -1);
    }
  }
  const out = new Array<number>(n).fill(-1);
  let i = n, j = m;
  while (i > 0 && j > 0) {
    const s = sim(i - 1, j - 1);
    if (s >= MIN_SIM && score[i][j] === score[i - 1][j - 1] + s) { out[i - 1] = j - 1; i--; j--; }
    else if (score[i][j] === score[i - 1][j]) i--;
    else j--;
  }
  return out;
}

const M_BLOCK = /<m>(.*?)<\/m>/g;

/**
 * Redaktori read mudeli ridade kujul (nagu eksport.py): põhitekst ja iga <m>-plokk
 * eraldi reana, sest marginaalia on pildil eraldi kast.
 */
export function editorRows(docTexts: string[]) {
  const texts: string[] = [], docLine: number[] = [], marg: boolean[] = [];
  docTexts.forEach((raw, i) => {
    const main = raw.replace(M_BLOCK, '').trim();
    if (main) { texts.push(main); docLine.push(i + 1); marg.push(false); }
    for (const m of raw.matchAll(M_BLOCK)) {
      if (m[1].trim()) { texts.push(m[1]); docLine.push(i + 1); marg.push(true); }
    }
  });
  return { texts, docLine, marg };
}
