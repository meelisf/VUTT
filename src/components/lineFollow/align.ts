// KATSE (spike/rea-jargimine): tekstiridade ja reavööde järjestust säilitav joondus.
// Kulu = |rea pikkus − vöödi tindi laius| (mõlemad normaliseeritud 90. protsentiiliga).
// Lubatud: uus vööt, sama vööt kui eelmine rida (tabel: „16 | öre" eraldi ridadel),
// vööt ilma tekstita (müra, transkribeerimata ala). Ankrud lõikavad joonduse lõikudeks.

export interface Anchor { text: number; band: number }

const P_SHARE = 0.35;
const P_SKIP = 0.25;

function alignSegment(L: number[], Wb: number[]): number[] {
  const n = L.length, m = Wb.length;
  if (!n) return [];
  if (!m) return new Array(n).fill(-1);
  const INF = 1e9;
  const D = Array.from({ length: n + 1 }, () => new Float64Array(m + 1).fill(INF));
  const B = Array.from({ length: n + 1 }, () => new Int8Array(m + 1));
  for (let j = 0; j <= m; j++) D[0][j] = j * P_SKIP;
  for (let i = 1; i <= n; i++) {
    for (let j = 1; j <= m; j++) {
      const c = Math.abs(Math.min(L[i - 1], 1.3) - Math.min(Wb[j - 1], 1.3));
      const o0 = D[i - 1][j - 1] + c;
      const o1 = i > 1 ? D[i - 1][j] + c * 0.5 + P_SHARE : INF;
      const o2 = D[i][j - 1] + P_SKIP;
      if (o0 <= o1 && o0 <= o2) { D[i][j] = o0; B[i][j] = 0; }
      else if (o1 <= o2) { D[i][j] = o1; B[i][j] = 1; }
      else { D[i][j] = o2; B[i][j] = 2; }
    }
  }
  let j = 1, best = INF;
  for (let jj = 1; jj <= m; jj++) {
    const v = D[n][jj] + (m - jj) * P_SKIP;
    if (v < best) { best = v; j = jj; }
  }
  const out = new Array(n).fill(0);
  let i = n;
  while (i > 0 && j > 0) {
    const k = B[i][j];
    if (k === 2) { j--; continue; }
    out[i - 1] = j - 1;
    if (k === 0) j--;
    i--;
  }
  return out;
}

function norm(v: number[]): number[] {
  const s = [...v].sort((a, b) => a - b);
  const p = s[Math.min(s.length - 1, Math.floor(0.9 * s.length))] || 1;
  return v.map(x => x / p);
}

/** Tagastab iga tekstirea kohta vöödi indeksi (−1 = vööti pole). */
export function alignLines(lineLengths: number[], bandWidths: number[], anchors: Anchor[]): number[] {
  const n = lineLengths.length, m = bandWidths.length;
  if (!n || !m) return new Array(n).fill(-1);
  const L = norm(lineLengths), Wb = norm(bandWidths);
  // Ainult kehtivad ja monotoonsed ankrud (hilisem võidab vastuolu korral)
  const valid: Anchor[] = [];
  for (const a of [...anchors].reverse()) {
    if (a.text < 0 || a.text >= n || a.band < 0 || a.band >= m) continue;
    if (valid.some(v => v.text === a.text || (v.text < a.text && v.band > a.band) || (v.text > a.text && v.band < a.band))) continue;
    valid.push(a);
  }
  valid.sort((a, b) => a.text - b.text);
  const out = new Array(n).fill(-1);
  let tPrev = -1, bPrev = -1;
  for (const seg of [...valid, { text: n, band: m }]) {
    const tIdx: number[] = []; for (let t = tPrev + 1; t < seg.text; t++) tIdx.push(t);
    const bIdx: number[] = []; for (let b = bPrev + 1; b < seg.band; b++) bIdx.push(b);
    const res = alignSegment(tIdx.map(t => L[t]), bIdx.map(b => Wb[b]));
    tIdx.forEach((t, k) => { out[t] = res[k] >= 0 ? bIdx[res[k]] : Math.max(bPrev, 0); });
    if (seg.text < n) out[seg.text] = seg.band;
    tPrev = seg.text; bPrev = seg.band;
  }
  return out;
}
