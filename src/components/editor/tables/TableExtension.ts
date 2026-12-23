// Tabelite ja looksulgude kuva ning klahvid CodeMirroris (ADR 0096).
// Tekst jääb dokumendis tekstiks: lahter on mark-dekoratsioon veeru laiusega, eraldaja on
// `atomicRanges` — lahtris EI kasutata Decoration.replace'i (vt editor/CLAUDE.md).
// Joonistatud looksulud: toimetajale eelvaade ploki all, lugejale ploki asemel.
import {
  Decoration, EditorView, WidgetType, keymap, RectangleMarker, layer,
} from '@codemirror/view';
import type { DecorationSet } from '@codemirror/view';
import { EditorSelection, EditorState, Prec, StateField, Transaction } from '@codemirror/state';
import type { Extension, Range } from '@codemirror/state';
import i18n from 'i18next';
import { renderVuttMarkup } from '../../../utils/renderVuttMarkup';
import { marginaliaField } from '../MarginaliaExtension';
import {
  addBraceSign, braceColumns, isBlock, partsOf, rowsWithin, withInner, breakCell, cellLines, colCount, fillCells, findBlocks, gridText, isSign, isSpan, parseTsv, placeAt,
  removeBraceSign,  stepCell, LB, tableOp, type Block, type BraceColumn, type TableOp, type TableRefusal, type TableResult,
} from './tableModel';

const FONT = '18px Georgia, Cambria, "Times New Roman", Times, serif';
const MAX_CELL = 320;
let ctx: CanvasRenderingContext2D | null | undefined;
function textWidth(s: string): number {
  if (ctx === undefined) {
    ctx = typeof document === 'undefined' || typeof CanvasRenderingContext2D === 'undefined'
      ? null : document.createElement('canvas').getContext('2d');
  }
  if (!ctx) return s.length * 9;
  ctx.font = FONT;
  return ctx.measureText(s).width;
}

export class BraceWidget extends WidgetType {
  private readonly key: string;
  constructor(readonly cols: BraceColumn[], readonly live: boolean) {
    super();
    this.key = JSON.stringify([cols, live]);
  }
  eq(o: BraceWidget) { return o.key === this.key; }
  toDOM(view: EditorView) {
    const box = this.draw(view, this.cols);
    if (this.live) box.classList.add('vutt-brace-live');
    // Vahe on ümbrise padding, MITTE margin: CodeMirror ei mõõda ploki välisveerist ja
    // iga klõps allpool läheks rea võrra mööda.
    const wrap = document.createElement('div');
    wrap.className = 'vutt-brace-wrap';
    wrap.append(box);
    return wrap;
  }
  private draw(view: EditorView, cols: BraceColumn[]): HTMLElement {
    const box = document.createElement('div');
    box.className = 'vutt-brace-view';
    for (const c of cols) {
      const el = document.createElement('div');
      if (c.sign) {
        el.className = `vutt-brace-sign vutt-brace-sign-${c.sign === '{' ? 'open' : 'close'}`;
      } else {
        el.className = 'vutt-brace-col';
        for (const item of c.items) {
          if (item.cols) { el.append(this.draw(view, item.cols)); continue; }
          const row = document.createElement('div');
          if (item.text.trim()) row.innerHTML = renderVuttMarkup(item.text);
          else row.textContent = '\u00a0';
          if (this.live) {
            row.addEventListener('mousedown', e => {
              e.preventDefault();
              view.dispatch({ selection: { anchor: Math.min(item.to, view.state.doc.length) } });
              view.focus();
            });
          }
          el.append(row);
        }
      }
      box.append(el);
    }
    return box;
  }
  ignoreEvent() { return true; }
}

/** `carets`: kohad lahtri vasakus servas, kus brauser joonistaks kursori EELMISSE lahtrisse.
 *  Tühjal lahtril kaugus rea algusest, muidu null (koht mõõdetakse tekstist). */
interface Sets { deco: DecorationSet; atomic: DecorationSet; carets: Map<number, number | null> }
const atomicMark = Decoration.mark({});

function build(state: EditorState): Sets {
  const text = state.doc.toString();
  const editable = state.facet(EditorView.editable);
  const deco: Range<Decoration>[] = [];
  const atomic: Range<Decoration>[] = [];
  const carets = new Map<number, number | null>();
  // Kursor ei peatu tägiridadel: sinna tippimine lõhuks ploki.
  const skipTags = (b: Block) => atomic.push(
    atomicMark.range(Math.max(0, b.from - 1), Math.min(b.openTo + 1, text.length)),
    atomicMark.range(b.closeFrom - 1, Math.min(b.to + 1, text.length)),
  );
  /** Looksulgude read taandega; sisemine rühm algab välimise tulba taandelt. */
  const braceLines = (b: Block, base: number) => {
    let left = base;
    const row = (from: number, cls: string) => deco.push(Decoration.line({
      class: `vutt-brace-line${cls}`, attributes: { style: `padding-left:${left}px` },
    }).range(from));
    for (const r of partsOf(b)) {
      if (isBlock(r)) {
        row(r.from, ' vutt-brace-innertag');
        row(r.closeFrom, ' vutt-brace-innertag');
        skipTags(r);
        braceLines(r, left + 26);
        continue;
      }
      const sign = isSign(r);
      if (sign) {
        left += 26;
        // Kursor ei peatu sulu real: eelmise rea lõpust järgmise algusse.
        atomic.push(atomicMark.range(r.from - 1, Math.min(r.to + 1, text.length)));
      }
      row(r.from, sign ? ' vutt-brace-signline' : '');
    }
  };
  for (const b of findBlocks(text)) {
    let label = '';
    let warn = false;
    if (b.type === 'brace') {
      const cols = braceColumns(b);
      if (!editable) {
        deco.push(Decoration.replace({ widget: new BraceWidget(cols, false), block: true }).range(b.from, b.to));
        continue;
      }
      braceLines(b, 16);
      deco.push(Decoration.widget({ widget: new BraceWidget(cols, true), block: true, side: 1 }).range(b.to));
      label = i18n.t('workspace:editor.tables.braceLabel');
    } else {
      const n = colCount(b);
      const width: number[] = [];
      const numeric: boolean[] = [];
      for (let c = 0; c < n; c++) {
        const vals = b.rows.filter(r => !isSpan(r, n) && r.cells[c])
          .flatMap(r => cellLines(text.slice(r.cells[c].from, r.cells[c].to)));
        width[c] = Math.round(Math.min(MAX_CELL, Math.max(34, ...vals.map(textWidth))) + 40);
        const full = vals.filter(v => v.trim());
        numeric[c] = full.length > 0 && full.filter(v => /^[\d\s½¼¾/.,]+$/.test(v)).length / full.length > 0.7;
      }
      const total = width.reduce((a, w) => a + w, 0);
      b.rows.forEach((r, i) => {
        const span = isSpan(r, n);
        const odd = !span && r.cells.length !== n;
        warn ||= odd;
        deco.push(Decoration.line({
          class: `vutt-tab-row${i === 0 ? ' vutt-tab-first' : ''}${span ? ' vutt-tab-span' : ''}${odd ? ' vutt-tab-odd' : ''}`,
          attributes: { style: `width:${total}px` },
        }).range(r.from));
        if (span) return;
        let left = 0;
        r.cells.forEach((c, k) => {
          if (editable) {
            carets.set(c.from, c.from === c.to ? left + (numeric[k] ? width[k] - 5 - textWidth(text.slice(c.to, c.end)) : 10) : null);
            for (let i = text.indexOf(LB, c.from); i >= 0 && i < c.to; i = text.indexOf(LB, i + 1)) carets.set(i + LB.length, null);
          }
          left += width[k];
          if (c.end > c.from) {
            deco.push(Decoration.mark({
              class: `vutt-tab-cell${numeric[k] ? ' vutt-tab-num' : ''}${k === n - 1 ? ' vutt-tab-last' : ''}`,
              attributes: { style: `width:${width[k]}px` },
              // Tühjas lahtris on lahter ja eraldaja sama vahemik: lahter PEAB olema välimine,
              // muidu jääb tippides eraldaja omaette lahtriks ja rida nihkub.
              inclusiveStart: true,
              // Viimase lahtri järel eraldajat ei ole: muidu jääks lõpus olev `<lb/>` lahtrist välja.
              inclusiveEnd: k === r.cells.length - 1,
            }).range(c.from, c.end));
          }
          if (c.end > c.to) {
            deco.push(Decoration.mark({ class: 'vutt-tab-sep' }).range(c.to, c.end));
            atomic.push(atomicMark.range(c.to, c.end));
          }
        });
      });
      label = i18n.t(warn ? 'workspace:editor.tables.labelOdd' : 'workspace:editor.tables.label', { rows: b.rows.length, cols: n });
    }
    const line = (from: number, l: string, end: boolean) => deco.push(Decoration.line({
      class: `vutt-tab-tagline${end ? ' vutt-tab-tagend' : ''}${warn ? ' vutt-tab-warn' : ''}`,
      attributes: { 'data-label': l },
    }).range(from));
    line(b.from, editable ? label : '', !editable);
    line(b.closeFrom, '', true);
    skipTags(b);
  }
  return { deco: Decoration.set(deco, true), atomic: Decoration.set(atomic, true), carets };
}

const tableField = StateField.define<Sets>({
  create: build,
  update(value, tr) {
    const editableChanged = tr.startState.facet(EditorView.editable) !== tr.state.facet(EditorView.editable);
    return tr.docChanged || editableChanged ? build(tr.state) : value;
  },
  // Madal prioriteet = VÄLIMINE span: kiri, märkused ja hall kiht jäävad lahtri sisse.
  provide: f => [
    Prec.low(EditorView.decorations.from(f, v => v.deco)),
    EditorView.atomicRanges.from(f, v => () => v.atomic),
  ],
});

const caretAt = (state: EditorState): number | null | undefined => {
  const sel = state.selection.main;
  return sel.empty ? state.field(tableField).carets.get(sel.head) : undefined;
};
// Kahe lahtri piiril valib brauser ise, kumma lahtri poole kursor joonistada, ja tühjal
// viimasel lahtril ei ole oma elementigi. Seal peidetakse brauseri kursor ja joonistatakse oma.
const caretHide = EditorView.decorations.compute(['selection', tableField], state => (
  caretAt(state) === undefined ? Decoration.none
    : Decoration.set(Decoration.line({ class: 'vutt-tab-owncaret' }).range(state.doc.lineAt(state.selection.main.head).from))
));
const caretLayer = layer({
  above: true,
  class: 'vutt-tab-caretlayer',
  update: u => u.docChanged || u.selectionSet || u.geometryChanged,
  markers(view) {
    const x = caretAt(view.state);
    if (x === undefined) return [];
    const pos = view.state.selection.main.head;
    const box = view.scrollDOM.getBoundingClientRect();
    const dx = view.scrollDOM.scrollLeft - box.left;
    const dy = view.scrollDOM.scrollTop - box.top;
    if (x !== null) {
      const { node } = view.domAtPos(view.state.doc.lineAt(pos).from);
      const row = (node instanceof Element ? node : node.parentElement)?.closest('.vutt-tab-row')?.getBoundingClientRect();
      return row ? [new RectangleMarker('vutt-tab-caret', row.left + x + dx, row.top + 5 + dy, null, 22)] : [];
    }
    const cell = inCell(view);
    const end = cell?.block.rows[cell.row].cells[cell.col].to === pos;
    const c = view.coordsAtPos(pos, end || view.state.doc.sliceString(pos, pos + LB.length) === LB ? -1 : 1);
    return c ? [new RectangleMarker('vutt-tab-caret', c.left + dx, c.top + dy, null, c.bottom - c.top)] : [];
  },
});

/** Rakendab mudeli tulemuse ühe tehinguna; tagastab keeldumise põhjuse. */
export function dispatchResult(view: EditorView, r: TableResult | null): TableRefusal | null {
  if (!r) return null;
  if (!r.ok) return r.reason;
  view.dispatch({
    changes: r.changes,
    selection: { anchor: r.cursor },
    scrollIntoView: true,
    annotations: Transaction.userEvent.of('input.format'),
  });
  return null;
}
export function runTableOp(view: EditorView, op: TableOp): TableRefusal | null {
  return dispatchResult(view, tableOp(view.state.doc.toString(), view.state.selection.main.head, op));
}

const inCell = (view: EditorView) => {
  if (!view.state.facet(EditorView.editable)) return null;
  const p = placeAt(view.state.doc.toString(), view.state.selection.main.head);
  return p && p.block.type === 'tab' && p.row >= 0 ? p : null;
};
const step = (dir: 1 | -1) => (view: EditorView) => {
  if (!inCell(view)) return false;
  dispatchResult(view, stepCell(view.state.doc.toString(), view.state.selection.main.head, dir));
  return true;
};
const key = (op: TableOp) => (view: EditorView) => {
  if (!inCell(view)) return false;
  runTableOp(view, op);
  return true;
};
interface Spot { pos: number; x: number; top: number; mid: number }
/** Kursori kohad lahtris koos ekraanikohaga; peidetud tägide sisse kohta ei teki. */
function cellSpots(view: EditorView, c: { from: number; to: number }): Spot[] {
  const text = view.state.doc.sliceString(c.from, c.to);
  const hidden = [...text.matchAll(/<\/?[a-z]+\d*\/?>/g)].map(m => [m.index, m.index + m[0].length]);
  const out: Spot[] = [];
  for (let i = 0; i <= text.length; i++) {
    if (hidden.some(([a, b]) => i > a && i < b)) continue;
    const r = view.coordsAtPos(c.from + i, i === text.length || text.startsWith(LB, i) ? -1 : 1);
    if (r) out.push({ pos: c.from + i, x: r.left, top: r.top, mid: (r.top + r.bottom) / 2 });
  }
  return out;
}
/** Üles/alla samas veerus: kõigepealt lahtri enda read, siis naaberrida. CodeMirrori oma
 *  liikumine hüppab mitmerealise lahtri teisest reast üle. */
const vertical = (dir: 1 | -1, extend: boolean) => (view: EditorView) => {
  const p = inCell(view);
  if (!p) return false;
  const sel = view.state.selection.main;
  const { rows } = p.block;
  const own = cellSpots(view, rows[p.row].cells[p.col]);
  const cur = own.find(s => s.pos === sel.head);
  if (!cur) return false;
  let line = own.filter(s => (s.top - cur.top) * dir > 6);
  if (!line.length) {
    let nextRow = rows[p.row + dir];
    if (!nextRow) {
      // Kohe kõrval olev teine tabel: samasse veergu, mitte rea lõppu.
      const b = findBlocks(view.state.doc.toString()).find(o => o.type === 'tab'
        && (dir > 0 ? o.from === p.block.to + 1 : o.to === p.block.from - 1));
      if (b) nextRow = b.rows[dir > 0 ? 0 : b.rows.length - 1];
    }
    const next = nextRow?.cells;
    if (!next?.length) return false;
    line = cellSpots(view, next[Math.min(p.col, next.length - 1)]);
  }
  if (!line.length) return false;
  const edge = dir > 0 ? Math.min(...line.map(s => s.top)) : Math.max(...line.map(s => s.top));
  const x = sel.goalColumn ?? cur.x;
  const hit = line.filter(s => Math.abs(s.top - edge) <= 6)
    .reduce((a, s) => (Math.abs(s.x - x) < Math.abs(a.x - x) ? s : a));
  view.dispatch({
    selection: EditorSelection.create([EditorSelection.range(extend ? sel.anchor : hit.pos, hit.pos, x)]),
    scrollIntoView: true,
    userEvent: 'select',
  });
  return true;
};
/** Reavahetus lahtri sees; tabelist väljas jääb tavaline Enter. */
export function breakLine(view: EditorView): TableRefusal | null {
  const { from, to } = view.state.selection.main;
  return dispatchResult(view, breakCell(view.state.doc.toString(), from, to));
}
const breakKey = (view: EditorView) => { if (!inCell(view)) return false; breakLine(view); return true; };
const isEditable = (view: EditorView) => view.state.facet(EditorView.editable);
/** Kustutus vastu plokki väljastpoolt: kursor läheb plokki, tägi ei kustu. */
function enterBlock(view: EditorView, pos: number, dir: 1 | -1): boolean {
  const b = withInner(findBlocks(view.state.doc.toString())).find(x => (dir < 0 ? x.to === pos - 1 : x.from === pos + 1));
  const rows = b ? rowsWithin(b) : [];
  if (!rows.length) return false;
  view.dispatch({ selection: { anchor: dir < 0 ? rows[rows.length - 1].to : rows[0].from } });
  return true;
}
// Lahtri piiril ei tohi kustutus eraldajat süüa (liidaks lahtrid ja nihutaks rea).
function backspace(view: EditorView): boolean {
  const s = view.state.selection.main;
  if (!s.empty || !isEditable(view)) return false;
  const p = inCell(view);
  if (!p) {
    const r = removeBraceSign(view.state.doc.toString(), s.head, -1);
    if (r) dispatchResult(view, r);
    return !!r || enterBlock(view, s.head, -1);
  }
  const r = p.block.rows[p.row];
  if (s.head !== r.cells[p.col].from) return false;
  if (p.col > 0) view.dispatch({ selection: { anchor: r.cells[p.col - 1].to } });
  else if (!r.text.replace(/[|\s]/g, '')) runTableOp(view, 'rowDelete');
  return true;
}
function del(view: EditorView): boolean {
  const s = view.state.selection.main;
  if (!s.empty || !isEditable(view)) return false;
  const p = inCell(view);
  if (p) return s.head === p.block.rows[p.row].cells[p.col].to;
  const r = removeBraceSign(view.state.doc.toString(), s.head, 1);
  if (r) dispatchResult(view, r);
  return !!r || enterBlock(view, s.head, 1);
}

// `{` ja `}` looksulgude sees: omaette reale, kursor kohe järgmisele.
const signInput = EditorView.inputHandler.of((view, from, to, typed) => {
  if ((typed !== '{' && typed !== '}') || from !== to || !isEditable(view)) return false;
  const r = addBraceSign(view.state.doc.toString(), from, typed);
  if (!r) return false;
  dispatchResult(view, r);
  return true;
});

// Tekst vastu tägirida (dokumendi alguses või lõpus muud kohta ei ole) saab oma rea.
const tagLineGuard = EditorState.transactionFilter.of(tr => {
  if (!tr.docChanged || !tr.isUserEvent('input.type')) return tr;
  let fix: { from: number; insert: string; cursor: number } | null = null;
  const text = tr.startState.doc.toString();
  tr.changes.iterChanges((from, to, _f, _t, ins) => {
    if (from !== to || !ins.length) return;
    const t = ins.toString();
    for (const b of withInner(findBlocks(text))) {
      if (from === b.from && !t.endsWith('\n')) fix = { from, insert: `${t}\n`, cursor: from + t.length };
      else if ((from === b.to || from === b.openTo) && !t.startsWith('\n')) fix = { from, insert: `\n${t}`, cursor: from + 1 + t.length };
    }
  });
  if (!fix) return tr;
  const f = fix as { from: number; insert: string; cursor: number };
  return [{ changes: { from: f.from, insert: f.insert }, selection: { anchor: f.cursor }, userEvent: 'input.type', scrollIntoView: true }];
});

/** Koht lahtris, mille kohal hiir on. `posAtCoords` üksi ei kõlba: tekstist paremal on lähim
 *  piir nähtamatu eraldaja lõpp, ehk JÄRGMINE lahter. */
function cellPos(view: EditorView, e: MouseEvent): { pos: number; from: number; to: number } | null {
  const raw = view.posAtCoords({ x: e.clientX, y: e.clientY }, false);
  const p = placeAt(view.state.doc.toString(), raw);
  if (!p || p.block.type !== 'tab' || p.row < 0) return null;
  const row = p.block.rows[p.row];
  const { node } = view.domAtPos(row.from);
  const line = (node instanceof Element ? node : node.parentElement)?.closest('.vutt-tab-row');
  if (!line) return null;
  const passed = [...line.querySelectorAll('.vutt-tab-cell')]
    .filter(el => el.getBoundingClientRect().right <= e.clientX).length;
  const c = row.cells[Math.min(passed, row.cells.length - 1)];
  // Koht valitakse kõigepealt rea, siis veeru järgi: `posAtCoords` annab teise rea alguses
  // koha ENNE `<lb/>`-i ja Backspace sööks esimese rea viimase tähe.
  const spots = cellSpots(view, c);
  if (!spots.length) return { pos: c.from, from: c.from, to: c.to };
  const near = Math.min(...spots.map(s => Math.abs(s.mid - e.clientY)));
  const { pos } = spots.filter(s => Math.abs(s.mid - e.clientY) <= near + 6)
    .reduce((a, s) => (Math.abs(s.x - e.clientX) < Math.abs(a.x - e.clientX) ? s : a));
  return { pos, from: c.from, to: c.to };
}

// Klõps ja lohistus lahtris; topeltklõps valib sõna, kolmikklõps lahtri sisu.
const mouse = EditorView.mouseSelectionStyle.of((view, event) => {
  if (event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey) return null;
  const hit = cellPos(view, event);
  if (!hit) return null;
  let anchor = event.shiftKey ? view.state.selection.main.anchor : hit.pos;
  return {
    get(e) {
      const head = cellPos(view, e)?.pos ?? view.posAtCoords({ x: e.clientX, y: e.clientY }, false);
      if (head === anchor && event.detail === 2) {
        const w = view.state.wordAt(anchor);
        if (w && w.from >= hit.from && w.to <= hit.to) return EditorSelection.create([w]);
      }
      if (head === anchor && event.detail > 2) return EditorSelection.single(hit.from, hit.to);
      return EditorSelection.single(anchor, head);
    },
    update(u) { if (u.docChanged) anchor = u.changes.mapPos(anchor); },
  };
});

function paste(event: ClipboardEvent, view: EditorView): boolean {
  if (view.state.field(marginaliaField).openMarks.length) return false;
  const t = event.clipboardData?.getData('text/plain') ?? '';
  const inside = inCell(view);
  if (inside ? !/[\t\n]/.test(t) : !t.includes('\t')) return false;
  const text = view.state.doc.toString();
  const s = view.state.selection.main;
  const grid = parseTsv(t);
  if (inside) dispatchResult(view, fillCells(text, s.head, grid));
  else {
    const line = view.state.doc.lineAt(s.from);
    const insert = `${s.from > line.from ? '\n' : ''}${gridText(grid)}${s.to < view.state.doc.lineAt(s.to).to ? '\n' : ''}`;
    view.dispatch({ changes: { from: s.from, to: s.to, insert }, selection: { anchor: s.from + insert.indexOf('<tab>') + 6 }, userEvent: 'input.paste' });
  }
  event.preventDefault();
  return true;
}

export type TableContext = 'tab' | 'brace' | null;
export function tableExtension(onContext: (c: TableContext) => void): Extension {
  return [
    tableField,
    caretHide,
    caretLayer,
    mouse,
    signInput,
    tagLineGuard,
    Prec.high(keymap.of([
      { key: 'Tab', run: step(1), shift: step(-1) },
      { key: 'Enter', run: key('rowBelow'), shift: breakKey },
      { key: 'Alt-Enter', run: breakKey },
      { key: 'Backspace', run: backspace },
      { key: 'Delete', run: del },
      { key: 'ArrowDown', run: vertical(1, false), shift: vertical(1, true) },
      { key: 'ArrowUp', run: vertical(-1, false), shift: vertical(-1, true) },
      { key: 'Alt-ArrowDown', run: key('shiftDown') },
      { key: 'Alt-ArrowUp', run: key('shiftUp') },
    ])),
    Prec.high(EditorView.domEventHandlers({ paste })),
    EditorView.updateListener.of(u => {
      if (u.docChanged || u.selectionSet) onContext(placeAt(u.state.doc.toString(), u.state.selection.main.head)?.block.type ?? null);
    }),
  ];
}
