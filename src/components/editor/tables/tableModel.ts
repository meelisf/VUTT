// Tabeli ja looksulgude mudel (ADR 0096) — puhtad funktsioonid stringidel, et
// servajuhud oleks testitavad ilma redaktorita.
//
// <tab> … </tab>: iga rida on üks tabelirida, lahtrite vahel ` | `, reavahetus lahtris `<lb/>`; rida ilma `|`-ta
// mitmeveerulises tabelis on üle kogu laiuse (vahetekst). <brace> … </brace>: rida, millel
// on ainult `{` või `}`, on trükitud sulg. Marginaaliaread (`<m>…</m>`) ei ole tabeli read:
// neid ei loeta ega muudeta, seepärast teeb iga toiming rea-, mitte plokikaupa muudatusi.

export interface Cell { from: number; to: number; /** eraldaja lõpp */ end: number }
export interface TableRow { from: number; to: number; text: string; cells: Cell[] }
export interface Block {
  type: 'tab' | 'brace';
  from: number;       // avava tägi algus
  openTo: number;     // avava tägi lõpp
  closeFrom: number;
  to: number;         // sulgeva tägi lõpp
  rows: TableRow[];
}
export interface Change { from: number; to: number; insert: string }
export type TableRefusal = 'mixed' | 'firstRow' | 'noNext' | 'notEmpty' | 'empty';
export type TableResult = { ok: true; changes: Change[]; cursor: number } | { ok: false; reason: TableRefusal };
export type TableOp =
  | 'rowBelow' | 'rowDelete' | 'colLeft' | 'colRight' | 'colDelete' | 'shiftDown' | 'shiftUp'
  | 'split' | 'mergeNext' | 'toggleSpan' | 'textAfter' | 'unwrap';

const SEP_RE = / ?\| ?/g;
const TAG_RE = /<\/?[a-z]+\d*\/?>/g;
export const LB = '<lb/>';
export const stripTags = (s: string) => s.replace(TAG_RE, '');
/** Lahtri read (`<lb/>` = reavahetus lahtri sees) ilma tägideta. */
export const cellLines = (s: string) => s.split(LB).map(stripTags);

function cellsOf(text: string, base: number): Cell[] {
  const out: Cell[] = [];
  let at = 0;
  for (const m of text.matchAll(SEP_RE)) {
    out.push({ from: base + at, to: base + m.index, end: base + m.index + m[0].length });
    at = m.index + m[0].length;
  }
  out.push({ from: base + at, to: base + text.length, end: base + text.length });
  return out;
}

export function findBlocks(text: string): Block[] {
  if (!text.includes('<tab>') && !text.includes('<brace>')) return [];
  const out: Block[] = [];
  let open: Block | null = null;
  let at = 0;
  for (const line of text.split('\n')) {
    const from = at;
    const to = at + line.length;
    at = to + 1;
    const tag = /^\s*<(\/?)(tab|brace)>\s*$/.exec(line);
    if (tag && !tag[1]) {
      open = { type: tag[2] as Block['type'], from, openTo: to, closeFrom: to, to, rows: [] };
    } else if (tag && open && open.type === tag[2]) {
      out.push({ ...open, closeFrom: from, to });
      open = null;
    } else if (open && !/^\s*<m>.*<\/m>\s*$/.test(line)) {
      open.rows.push({ from, to, text: line, cells: open.type === 'tab' ? cellsOf(line, from) : [] });
    }
  }
  return out;
}

export const colCount = (b: Block) => Math.max(1, ...b.rows.map(r => r.cells.length));
export const isSpan = (r: TableRow, cols: number) => cols > 1 && r.cells.length === 1;

export interface Place { block: Block; row: number; col: number }
export function placeAt(text: string, pos: number): Place | null {
  const block = findBlocks(text).find(b => pos >= b.from && pos <= b.to);
  if (!block) return null;
  const row = block.rows.findIndex(r => pos >= r.from && pos <= r.to);
  if (row < 0) return { block, row, col: -1 };
  const cells = block.rows[row].cells;
  const col = cells.findIndex(c => pos >= c.from && pos <= c.to);
  return { block, row, col: col < 0 ? cells.length - 1 : col };
}

export function applyChanges(text: string, changes: Change[]): string {
  let out = text;
  for (const c of [...changes].sort((a, b) => b.from - a.from || b.to - a.to)) {
    out = out.slice(0, c.from) + c.insert + out.slice(c.to);
  }
  return out;
}

/** Kursori koht lahtri lõpus pärast muudatusi. */
function cursorIn(text: string, changes: Change[], blockFrom: number, row: number, col: number): number {
  const block = findBlocks(applyChanges(text, changes)).find(b => b.from === blockFrom);
  const r = block?.rows[Math.min(Math.max(0, row), block.rows.length - 1)];
  if (!r) return blockFrom;
  return r.cells[Math.min(Math.max(0, col), r.cells.length - 1)].to;
}

interface Draft { src?: TableRow; cells: string[]; span: boolean }
const rowText = (cells: string[]) => cells.join(' | ').trim();
const draftText = (d: Draft) => (d.span ? d.cells[0] : rowText(d.cells));

function drafts(text: string, b: Block): Draft[] {
  const n = colCount(b);
  return b.rows.map(src => {
    const cells = src.cells.map(c => text.slice(c.from, c.to));
    const span = isSpan(src, n);
    while (!span && cells.length < n) cells.push('');
    return { src, cells, span };
  });
}

/** Ridade võrdlus → muudatused ainult ridadel, mis päriselt muutusid. */
function diffRows(b: Block, next: Draft[]): Change[] {
  const changes: Change[] = [];
  const kept = new Set(next.map(d => d.src));
  for (const r of b.rows) if (!kept.has(r)) changes.push({ from: r.from, to: r.to + 1, insert: '' });
  let head: Change = { from: b.openTo, to: b.openTo, insert: '' };
  const flush = (orig: string | null) => { if (orig === null ? head.insert : head.insert !== orig) changes.push(head); };
  let orig: string | null = null;
  for (const d of next) {
    if (d.src) {
      flush(orig);
      head = { from: d.src.from, to: d.src.to, insert: draftText(d) };
      orig = d.src.text;
    } else head = { ...head, insert: `${head.insert}\n${draftText(d)}` };
  }
  flush(orig);
  return changes.sort((x, y) => x.from - y.from);
}

export function tableOp(text: string, pos: number, op: TableOp): TableResult | null {
  const p = placeAt(text, pos);
  if (!p) return null;
  const { block: b } = p;

  if (op === 'textAfter') {
    return { ok: true, changes: [{ from: b.to, to: b.to, insert: '\n' }], cursor: b.to + 1 };
  }
  if (op === 'unwrap') {
    const changes: Change[] = [{ from: b.from, to: b.openTo + 1, insert: '' }];
    if (b.type === 'tab') {
      for (const r of b.rows) {
        const t = r.cells.map(c => text.slice(c.from, c.to).trim()).filter(Boolean).join(' ')
          .split(LB).join('\n');
        if (t !== r.text) changes.push({ from: r.from, to: r.to, insert: t });
      }
    }
    // Sulgev täg koos eelneva reavahetusega; ridadeta plokil on see juba ava-tägiga läinud.
    changes.push({ from: Math.max(b.openTo + 1, b.closeFrom - 1), to: b.to, insert: '' });
    return { ok: true, changes, cursor: b.from };
  }
  if (b.type !== 'tab') return null;
  const row = Math.max(0, p.row);
  const col = Math.max(0, p.col);

  if (op === 'split') {
    if (row === 0) return { ok: false, reason: 'firstRow' };
    const at = b.rows[row].from;
    const insert = '</tab>\n<tab>\n';
    return { ok: true, changes: [{ from: at, to: at, insert }], cursor: pos + insert.length };
  }
  if (op === 'mergeNext') {
    const next = findBlocks(text).find(x => x.from > b.to);
    if (!next || next.type !== 'tab') return { ok: false, reason: 'noNext' };
    if (/<pb\s*\/>/.test(text.slice(b.to, next.from))) return { ok: false, reason: 'mixed' };
    return {
      ok: true, cursor: pos,
      changes: [
        { from: Math.max(b.openTo, b.closeFrom - 1), to: b.to, insert: '' },
        { from: next.from, to: Math.min(next.openTo + 1, text.length), insert: '' },
      ],
    };
  }

  const g = drafts(text, b);
  const n = colCount(b);
  const blank = (): Draft => ({ cells: Array(n).fill(''), span: false });
  const done = (next: Draft[], r: number, c: number): TableResult => {
    const changes = diffRows(b, next);
    return { ok: true, changes, cursor: cursorIn(text, changes, b.from, r, c) };
  };
  if (g.length === 0) return done([blank()], 0, 0);
  // Nihutamine käib ainult tavaridade vahel; üle laiuse rida jääb paigale.
  const plain = g.filter(d => !d.span);
  const at = plain.indexOf(g[row]);
  const tail = (d: Draft) => d.cells.slice(col);

  switch (op) {
    case 'rowBelow': g.splice(row + 1, 0, blank()); return done(g, row + 1, 0);
    case 'rowDelete':
      if (g.length === 1) return tableOp(text, pos, 'unwrap');
      g.splice(row, 1);
      return done(g, Math.min(row, g.length - 1), col);
    case 'colLeft': g.forEach(d => { if (!d.span) d.cells.splice(col, 0, ''); }); return done(g, row, col);
    case 'colRight': g.forEach(d => { if (!d.span) d.cells.splice(col + 1, 0, ''); }); return done(g, row, col + 1);
    case 'colDelete':
      if (n === 1 || g[row].span) return tableOp(text, pos, 'unwrap');
      g.forEach(d => { if (!d.span) d.cells.splice(col, 1); });
      return done(g, row, col - 1);
    case 'toggleSpan': {
      const d = g[row];
      if (d.span) { d.span = false; d.cells = [d.cells[0], ...Array(n - 1).fill('')]; }
      else if (n > 1) { d.span = true; d.cells = [d.cells.map(c => c.trim()).filter(Boolean).join(' ')]; }
      return done(g, row, 0);
    }
    case 'shiftDown': {
      if (at < 0) return { ok: false, reason: 'mixed' };
      if (tail(plain[plain.length - 1]).some(Boolean)) { const d = blank(); g.push(d); plain.push(d); }
      for (let i = plain.length - 1; i > at; i--) plain[i].cells.splice(col, n - col, ...tail(plain[i - 1]));
      plain[at].cells.fill('', col);
      return done(g, g.indexOf(plain[at + 1]), col);
    }
    case 'shiftUp': {
      if (at < 1 || tail(plain[at - 1]).some(Boolean)) return { ok: false, reason: 'notEmpty' };
      for (let i = at; i < plain.length; i++) plain[i - 1].cells.splice(col, n - col, ...tail(plain[i]));
      const last = plain[plain.length - 1];
      last.cells.fill('', col);
      const target = g.indexOf(plain[at - 1]);
      if (!last.cells.some(Boolean)) g.splice(g.indexOf(last), 1);
      return done(g, target, col);
    }
  }
}

/** Järgmine/eelmine lahter; tabeli lõpus lisandub rida. */
export function stepCell(text: string, pos: number, dir: 1 | -1): TableResult | null {
  const p = placeAt(text, pos);
  if (!p || p.block.type !== 'tab' || p.row < 0) return null;
  const all = p.block.rows.flatMap(r => r.cells);
  const i = all.indexOf(p.block.rows[p.row].cells[p.col]) + dir;
  if (i < 0) return { ok: true, changes: [], cursor: pos };
  if (i < all.length) return { ok: true, changes: [], cursor: all[i].to };
  return tableOp(text, p.block.rows[p.row].from, 'rowBelow');
}

/** Lõikelaua ruudustik alates kursori lahtrist (Excel, või read ühte veergu). */
export function fillCells(text: string, pos: number, src: string[][]): TableResult | null {
  const p = placeAt(text, pos);
  if (!p || p.block.type !== 'tab' || p.row < 0) return null;
  const g = drafts(text, p.block);
  const n = Math.max(colCount(p.block), p.col + Math.max(...src.map(r => r.length)));
  const grow = (d: Draft) => { while (d.cells.length < n) d.cells.push(''); };
  src.forEach((vals, i) => {
    const r = p.row + i;
    if (r >= g.length) g.push({ cells: [], span: false });
    g[r].span = false;
    grow(g[r]);
    vals.forEach((v, k) => { g[r].cells[p.col + k] = v; });
  });
  g.forEach(d => { if (!d.span) grow(d); });
  const changes = diffRows(p.block, g);
  return { ok: true, changes, cursor: cursorIn(text, changes, p.block.from, p.row, p.col) };
}

/** Reavahetus lahtri sees (Shift+Enter); valik asendatakse, kui see on tervikuna lahtris. */
export function breakCell(text: string, from: number, to: number): TableResult | null {
  const p = placeAt(text, from);
  if (!p || p.block.type !== 'tab' || p.row < 0) return null;
  const c = p.block.rows[p.row].cells[p.col];
  if (to > c.to) return { ok: false, reason: 'mixed' };
  return { ok: true, changes: [{ from, to, insert: LB }], cursor: from + LB.length };
}

/** Tabeldusmärkidega tekst → ruudustik. Literaalne `|` lahtris saab `¦`-ks (ADR 0096).
 *  Excel paneb mitmerealise lahtri jutumärkidesse ("a\nb") → `<lb/>`. */
export function parseTsv(t: string): string[][] {
  const quoted = t.replace(/\r/g, '').replace(/\n+$/, '')
    .replace(/(^|[\t\n])"((?:[^"]|"")*)"(?=[\t\n]|$)/g, (_, pre: string, v: string) => pre + v.replace(/""/g, '"').replace(/\n/g, '\u0001'));
  return quoted.split('\n').map(r => r.split('\t')
    .map(x => stripTags(x).split('\u0001').map(l => l.trim()).join(LB).replace(/\|/g, '¦')));
}
export const gridText = (grid: string[][]) => `<tab>\n${grid.map(rowText).join('\n')}\n</tab>`;

/** Nimetused ja summad kahe jadana: toores OCR annab veerud segamini, järjekord kummaski püsib. */
export function pairLines(lines: string[]) {
  const freq = new Map<string, number>();
  for (const l of lines) {
    const m = /^\d+ (\S+)$/.exec(l);
    if (m) freq.set(m[1], (freq.get(m[1]) ?? 0) + 1);
  }
  const unit = [...freq].sort((a, b) => b[1] - a[1])[0]?.[0];
  const names: string[] = [];
  const sums: [string, string][] = [];
  for (const l of lines) {
    const m = /^(\d+)(?: (\S+))?$/.exec(l);
    if (m && (!m[2] || m[2] === unit)) sums.push([m[1], m[2] ?? '']);
    else names.push(l);
  }
  const grid = Array.from({ length: Math.max(names.length, sums.length) },
    (_, i) => [names[i] ?? '', ...(sums[i] ?? ['', ''])]);
  return { names: names.length, sums: sums.length, grid };
}

function selectedLines(text: string, from: number, to: number) {
  const a = text.lastIndexOf('\n', from - 1) + 1;
  // Kolmikklõps haarab ka järgmise rea alguse — see rida valikusse ei kuulu.
  const last = to > from && text[to - 1] === '\n' ? to - 1 : to;
  const nl = text.indexOf('\n', last);
  const z = nl === -1 ? text.length : nl;
  return { from: a, to: z, text: text.slice(a, z) };
}
const structural = (s: string) => /<\/?(?:m|tab|brace)>|<pb\s*\/>/.test(s);

/** Valitud read → tabel; valikuta tühi 2×3 tabel kursori rea järele. Kuju valitakse ise:
 *  valmis eraldajatega read jäävad ridadeks, segamini nimetused ja summad pannakse paari,
 *  muu tekst jääb üheveeruliseks. */
export function makeTable(text: string, selFrom: number, selTo: number):
  (TableResult & { names?: number; sums?: number }) {
  if (findBlocks(text).some(b => b.from <= selTo && b.to >= selFrom)) return { ok: false, reason: 'mixed' };
  const s = selectedLines(text, selFrom, selTo);
  if (structural(s.text)) return { ok: false, reason: 'mixed' };
  if (selFrom === selTo) {
    const pre = s.text ? `${s.text}\n` : '';
    return { ok: true, changes: [{ from: s.from, to: s.to, insert: `${pre}<tab>\n|  |\n|  |\n</tab>` }], cursor: s.from + pre.length + 6 };
  }
  const lines = s.text.split('\n').map(l => l.trim()).filter(Boolean);
  if (!lines.length) return { ok: false, reason: 'empty' };
  let grid: string[][];
  let info: { names?: number; sums?: number } = {};
  const p = pairLines(lines.map(l => l.replace(/\|/g, '¦')));
  if (lines.filter(l => /\t| \| /.test(l)).length > lines.length / 2) grid = lines.map(l => l.split(/\t| ?\| ?/));
  else if (p.sums > 1 && p.names > 0) { grid = p.grid; info = { names: p.names, sums: p.sums }; }
  else grid = lines.map(l => [l.replace(/\|/g, '¦')]);
  return { ok: true, changes: [{ from: s.from, to: s.to, insert: gridText(grid) }], cursor: s.from + 6, ...info };
}

/** Valitud read → looksulud. Vana kuju (`{` iga alternatiivi ees, `}` rea lõpus) teisendub. */
export function makeBrace(text: string, selFrom: number, selTo: number): TableResult {
  if (findBlocks(text).some(b => b.from <= selTo && b.to >= selFrom)) return { ok: false, reason: 'mixed' };
  const s = selectedLines(text, selFrom, selTo);
  if (structural(s.text)) return { ok: false, reason: 'mixed' };
  if (selFrom === selTo) {
    const pre = s.text ? `${s.text}\n` : '';
    return { ok: true, changes: [{ from: s.from, to: s.to, insert: `${pre}<brace>\n\n</brace>` }], cursor: s.from + pre.length + 8 };
  }
  const out: string[] = [];
  let inside = false;
  for (const raw of s.text.split('\n').map(l => l.trim()).filter(Boolean)) {
    const opens = raw.startsWith('{');
    const closes = raw.endsWith('}');
    const body = raw.replace(/^\{/, '').replace(/\}$/, '').trim();
    if (opens && !inside) { out.push('{'); inside = true; }
    if (!opens && !closes && inside) { out.push('}'); inside = false; }
    if (body) out.push(body);
    if (closes) { out.push('}'); inside = false; }
  }
  if (!out.length) return { ok: false, reason: 'empty' };
  return { ok: true, changes: [{ from: s.from, to: s.to, insert: `<brace>\n${out.join('\n')}\n</brace>` }], cursor: s.from + 8 + out[0].length };
}

export const isSign = (r: TableRow) => /^\s*[{}]\s*$/.test(r.text);

/** Sulg kursori kohale OMAETTE reale, kursor järgmise rea algusse. Kui sama sulg juba järgneb,
 *  hüpatakse sellest üle, mitte ei lisata teist. */
export function addBraceSign(text: string, pos: number, sign: '{' | '}'): TableResult | null {
  const p = placeAt(text, pos);
  if (!p || p.block.type !== 'brace' || p.row < 0) return null;
  const { rows } = p.block;
  const r = rows[p.row];
  const next = rows[p.row + 1];
  if (pos === r.to && r.text.trim() && next?.text.trim() === sign && rows[p.row + 2]) {
    return { ok: true, changes: [], cursor: rows[p.row + 2].from };
  }
  const insert = `${text.slice(r.from, pos).trim() ? '\n' : ''}${sign}\n`;
  return { ok: true, changes: [{ from: pos, to: pos, insert }], cursor: pos + insert.length };
}

/** Kustutus sulu kõrval võtab ära ainult sulu rea; plokkide tekst ei liitu kokku. */
export function removeBraceSign(text: string, pos: number, dir: 1 | -1): TableResult | null {
  const p = placeAt(text, pos);
  if (!p || p.block.type !== 'brace' || p.row < 0) return null;
  const r = p.block.rows[p.row];
  if (pos !== (dir < 0 ? r.from : r.to)) return null;
  const s = p.block.rows[p.row + dir];
  // Ploki serv: tägi kõrval ei kustutata midagi.
  if (!s) return p.block.rows.length === 1 && !r.text ? tableOp(text, pos, 'unwrap') : { ok: true, changes: [], cursor: pos };
  if (!isSign(s)) return null;
  if (dir < 0 && !r.text.trim()) {
    const before = Math.max(p.block.openTo, s.from - 1);
    const onlyRow = p.block.rows.length === 2;
    return { ok: true, changes: [{ from: before, to: r.to, insert: onlyRow ? '\n' : '' }], cursor: onlyRow ? before + 1 : before };
  }
  const len = s.to + 1 - s.from;
  return { ok: true, changes: [{ from: s.from, to: s.to + 1, insert: '' }], cursor: dir < 0 ? pos - len : pos };
}

export interface BraceColumn { sign?: '{' | '}'; items: { text: string; to: number }[] }
export function braceColumns(b: Block): BraceColumn[] {
  const cols: BraceColumn[] = [{ items: [] }];
  for (const r of b.rows) {
    const t = r.text.trim();
    if (t === '{' || t === '}') cols.push({ sign: t, items: [] }, { items: [] });
    else cols[cols.length - 1].items.push({ text: r.text, to: r.to });
  }
  return cols.filter(c => c.sign || c.items.length);
}

const range = (from: number, count: number) => Array.from({ length: count }, (_, i) => from + i);
export interface PaperLines {
  /** Iga tekstirea numbrid paberil (indeks 0 = esimene rida); tägi- ja sulureal tühi. */
  lines: number[][];
  /** Looksulgude joonise numbrid ploki alguskoha järgi. */
  braces: Map<number, number[]>;
}
/** Reanumber = rida PABERIL (ADR 0096). Looksulgude plokid on tekstis üksteise all, lehel
 *  kõrvuti, seega annab ridade arvu kõrgeim tulp. Ilma plokita lehel null: number = tekstirida. */
export function paperLines(text: string): PaperLines | null {
  const blocks = findBlocks(text);
  if (!blocks.length) return null;
  const starts = new Map<number, number[]>();
  const braces = new Map<number, number[]>();
  const lines: number[][] = [];
  let next = 1;
  let pos = 0;
  let k = 0;
  for (const l of text.split('\n')) {
    while (k < blocks.length && pos > blocks[k].to) k++;
    const b = blocks[k];
    let nums: number[];
    if (!b || pos < b.from) nums = range(next, 1);
    else {
      if (pos === b.from && b.type === 'brace') {
        const n = Math.max(1, ...braceColumns(b).map(c => c.items.length));
        braces.set(b.from, range(next, n));
        next += n;
      }
      if (pos === b.from && b.type === 'tab') {
        for (const r of b.rows) starts.set(r.from, range(0, Math.max(...r.cells.map(c => text.slice(c.from, c.to).split(LB).length))));
      }
      nums = (starts.get(pos) ?? []).map(i => next + i);
    }
    lines.push(nums);
    next += nums.length;
    pos += l.length + 1;
  }
  return { lines, braces };
}
