/**
 * Redaktori ridade sidumine mudeli ridadega (#897). Algoritm on spike'ist
 * (`spike/rea-jargimine:vlmBoxes.ts`) muutmata: partii 1 peal 31 838 reast 1 vale.
 */

/** [x0, y0, x1, y1], 0–1 pildi suhtes. */
export type Box = [number, number, number, number];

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
