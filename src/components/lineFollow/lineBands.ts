// KATSE (spike/rea-jargimine): pseudo-reatuvastus projektsiooniprofiilist.
// Pythoni katse (scratchpad) port: taustanormaliseeritud tint → kalde otsing nihke
// kaudu → reavöödid profiilist → iga vöödi oma kalle tindi raskuskeskmetest.
// Tulemus on pildi suhtelistes koordinaatides (0..1), et kuvamine ei sõltuks
// töölaiusest.

export interface LineBand {
  /** Rööpkülik: vasak-üla, parem-üla, parem-ala, vasak-ala; x,y ∈ [0,1]. */
  poly: [number, number][];
  /** Tindi laius sisuala laiuse osana — joondus võrdleb seda rea pikkusega. */
  width: number;
}

const WORK_W = 1200;

function percentile(arr: ArrayLike<number>, p: number): number {
  const a = Array.from(arr).sort((x, y) => x - y);
  if (!a.length) return 0;
  return a[Math.min(a.length - 1, Math.floor((p / 100) * a.length))];
}

function median(arr: number[]): number {
  return percentile(arr, 50);
}

export async function detectLineBands(img: HTMLImageElement): Promise<LineBand[]> {
  const W = Math.min(WORK_W, img.naturalWidth);
  const H = Math.round(img.naturalHeight * (W / img.naturalWidth));
  const cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  if (!ctx) return [];
  ctx.drawImage(img, 0, 0, W, H);
  const rgba = ctx.getImageData(0, 0, W, H).data;
  const gray = new Float32Array(W * H);
  for (let i = 0; i < W * H; i++) gray[i] = 0.299 * rgba[4 * i] + 0.587 * rgba[4 * i + 1] + 0.114 * rgba[4 * i + 2];

  // Taust: väike pilt + bilineaarne tagasiskaleerimine (odav suur hägu)
  const sw = Math.max(8, Math.round(W / 30)), sh = Math.max(8, Math.round(H / 30));
  const small = document.createElement('canvas');
  small.width = sw; small.height = sh;
  const sctx = small.getContext('2d', { willReadFrequently: true })!;
  sctx.imageSmoothingQuality = 'high';
  sctx.drawImage(img, 0, 0, sw, sh);
  const sdata = sctx.getImageData(0, 0, sw, sh).data;
  const sgray = new Float32Array(sw * sh);
  for (let i = 0; i < sw * sh; i++) sgray[i] = 0.299 * sdata[4 * i] + 0.587 * sdata[4 * i + 1] + 0.114 * sdata[4 * i + 2];
  // Paber: hele madalresolutsiooniline ruut, mille kõik naabrid on samuti heledad
  const pthr = 0.7 * percentile(sgray, 90);
  const paper = new Uint8Array(sw * sh);
  for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) {
    let ok = 1;
    for (let dy = -1; dy <= 1 && ok; dy++) for (let dx = -1; dx <= 1; dx++) {
      const xx = x + dx, yy = y + dy;
      if (xx < 0 || yy < 0 || xx >= sw || yy >= sh || sgray[yy * sw + xx] <= pthr) { ok = 0; break; }
    }
    paper[y * sw + x] = ok;
  }
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(small, 0, 0, W, H);
  const bgData = ctx.getImageData(0, 0, W, H).data;

  const ink = new Uint8Array(W * H);
  const colInk = new Float32Array(W), rowInk = new Float32Array(H);
  for (let y = 0; y < H; y++) {
    const py = Math.min(sh - 1, Math.floor((y * sh) / H));
    for (let x = 0; x < W; x++) {
      const i = y * W + x;
      const px = Math.min(sw - 1, Math.floor((x * sw) / W));
      if (!paper[py * sw + px]) continue;
      const bg = 0.299 * bgData[4 * i] + 0.587 * bgData[4 * i + 1] + 0.114 * bgData[4 * i + 2] + 1;
      if (gray[i] / bg < 0.8) { ink[i] = 1; colInk[x]++; rowInk[y]++; }
    }
  }
  // Mustad servad: veerg/rida üle 35 % tindine
  let c0 = 0, c1 = W - 1, r0 = 0, r1 = H - 1;
  while (c0 < W && colInk[c0] / H > 0.35) c0++;
  while (c1 > c0 && colInk[c1] / H > 0.35) c1--;
  while (r0 < H && rowInk[r0] / W > 0.35) r0++;
  while (r1 > r0 && rowInk[r1] / W > 0.35) r1--;

  const xs: number[] = [], ys: number[] = [];
  for (let y = r0; y <= r1; y++) for (let x = c0; x <= c1; x++) if (ink[y * W + x]) { xs.push(x); ys.push(y); }
  if (xs.length < 100) return [];

  // Kalle: nihutatud y' = y + x·tan(a); parim = suurim profiili dispersioon
  const OFF = Math.ceil(W * 0.06) + 1;
  const plen = H + 2 * OFF;
  const profileFor = (t: number) => {
    const p = new Float32Array(plen);
    for (let k = 0; k < xs.length; k++) {
      const yy = Math.round(ys[k] + xs[k] * t) + OFF;
      if (yy >= 0 && yy < plen) p[yy]++;
    }
    return p;
  };
  let bestT = 0, bestV = -1;
  for (let a = -3; a <= 3.001; a += 0.25) {
    const t = Math.tan((a * Math.PI) / 180);
    const p = profileFor(t);
    let s = 0, s2 = 0;
    for (let i = 0; i < plen; i++) { s += p[i]; s2 += p[i] * p[i]; }
    const v = s2 / plen - (s / plen) ** 2;
    if (v > bestV) { bestV = v; bestT = t; }
  }
  const prof = profileFor(bestT);

  // Reakõrgus autokorrelatsioonist
  let mean = 0;
  for (let i = 0; i < plen; i++) mean += prof[i];
  mean /= plen;
  let lag = 12, bestAc = -Infinity;
  for (let L = 12; L < 200 && L < plen; L++) {
    let ac = 0;
    for (let i = 0; i + L < plen; i++) ac += (prof[i] - mean) * (prof[i + L] - mean);
    if (ac > bestAc) { bestAc = ac; lag = L; }
  }
  const k = Math.max(3, Math.floor(lag / 4));
  const sm = new Float32Array(plen);
  for (let i = 0; i < plen; i++) {
    let s = 0, n = 0;
    for (let j = i - (k >> 1); j <= i + (k >> 1); j++) if (j >= 0 && j < plen) { s += prof[j]; n++; }
    sm[i] = s / n;
  }
  let smMax = 0;
  for (let i = 0; i < plen; i++) smMax = Math.max(smMax, sm[i]);
  const thr = 0.12 * median(Array.from(sm).filter(v => v > smMax * 0.05));

  let runs: [number, number][] = [];
  let start = -1;
  for (let i = 0; i <= plen; i++) {
    const on = i < plen && sm[i] > thr;
    if (on && start < 0) start = i;
    if (!on && start >= 0) { runs.push([start, i]); start = -1; }
  }
  runs = runs.filter(([a, b]) => b - a > lag * 0.25);
  // Liiga kõrge vööt = kokku kleepunud read → poolita kohalike miinimumide kohalt
  let bands: [number, number][] = [];
  for (const [a, b] of runs) {
    const n = Math.round((b - a) / lag);
    if (n < 2) { bands.push([a, b]); continue; }
    const edges = [0];
    for (let j = 1; j < n; j++) {
      const c = Math.floor((j * (b - a)) / n), w = Math.floor(lag / 3);
      let lo = Math.max(1, c - w), best = lo;
      const hi = Math.min(b - a - 1, c + w);
      for (; lo < hi; lo++) if (sm[a + lo] < sm[a + best]) best = lo;
      edges.push(best);
    }
    edges.push(b - a);
    for (let j = 0; j < n; j++) bands.push([a + edges[j], a + edges[j + 1]]);
  }
  // Tühjad vöödid (tindi summa < 12 % mediaanist) välja
  const inkOf = bands.map(([a, b]) => { let s = 0; for (let i = a; i < b; i++) s += prof[i]; return s; });
  const medInk = median(inkOf);
  bands = bands.filter((_, i) => inkOf[i] > 0.12 * medInk);
  if (!bands.length) return [];

  // Pikslid vöötidesse
  const bandOf = new Int32Array(plen).fill(-1);
  bands.forEach(([a, b], bi) => { for (let i = a; i < b; i++) bandOf[i] = bi; });
  const nb = bands.length;
  const xl = new Float32Array(nb).fill(Infinity), xr = new Float32Array(nb).fill(-Infinity);
  const yp = new Float32Array(xs.length);
  for (let i = 0; i < xs.length; i++) {
    yp[i] = ys[i] + xs[i] * bestT + OFF;
    const bi = bandOf[Math.round(yp[i])] ?? -1;
    if (bi < 0) continue;
    if (xs[i] < xl[bi]) xl[bi] = xs[i];
    if (xs[i] > xr[bi]) xr[bi] = xs[i];
  }
  const sumL = new Float32Array(nb), nL = new Float32Array(nb), sumR = new Float32Array(nb), nR = new Float32Array(nb);
  for (let i = 0; i < xs.length; i++) {
    const bi = bandOf[Math.round(yp[i])] ?? -1;
    if (bi < 0) continue;
    const xm = (xl[bi] + xr[bi]) / 2;
    if (xs[i] < xm) { sumL[bi] += yp[i]; nL[bi]++; } else { sumR[bi] += yp[i]; nR[bi]++; }
  }
  const contentW = Math.max(1, c1 - c0);
  const out: LineBand[] = [];
  bands.forEach(([a, b], bi) => {
    if (!isFinite(xl[bi])) return;
    const mid = (a + b) / 2;
    const yl = nL[bi] ? sumL[bi] / nL[bi] : mid;
    const yr = nR[bi] ? sumR[bi] / nR[bi] : mid;
    const xm = (xl[bi] + xr[bi]) / 2;
    const span = Math.max(1, (xr[bi] - xl[bi]) / 2);
    const slope = (yr - yl) / span;
    const h2 = (b - a) / 2;
    // y' raskuskese otspunktides → tagasi originaali: y = y' − OFF − x·t
    const yAt = (x: number) => yl + slope * (x - (xl[bi] + xm) / 2) - OFF - x * bestT;
    const L = xl[bi], R = xr[bi];
    out.push({
      poly: [
        [L / W, (yAt(L) - h2) / H],
        [R / W, (yAt(R) - h2) / H],
        [R / W, (yAt(R) + h2) / H],
        [L / W, (yAt(L) + h2) / H],
      ],
      width: (R - L) / contentW,
    });
  });
  return out;
}
