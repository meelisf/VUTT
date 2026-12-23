// Reanumbrid lehel, kus on tabel või looksulud (ADR 0096): number = rida paberil.
import { StateField, type Extension } from '@codemirror/state';
import { GutterMarker, lineNumbers, lineNumberWidgetMarker } from '@codemirror/view';
import { findBlocks, paperLines, type PaperLines } from './tableModel';
import { BraceWidget } from './TableExtension';

const field = StateField.define<PaperLines | null>({
  create: s => paperLines(s.doc.toString()),
  update: (v, tr) => (tr.docChanged ? paperLines(tr.state.doc.toString()) : v),
});

class NumbersMarker extends GutterMarker {
  constructor(readonly text: string) { super(); }
  eq(o: GutterMarker) { return o instanceof NumbersMarker && o.text === this.text; }
  toDOM() {
    const el = document.createElement('div');
    el.className = 'vutt-brace-numbers';
    el.textContent = this.text;
    return el;
  }
}

export function paperLineNumbers(): Extension {
  return [
    field,
    lineNumbers({
      // CodeMirror küsib laiuse jaoks ka reast suuremat numbrit → `undefined`, jääb arv ise.
      formatNumber: (n, state) => state.field(field, false)?.lines[n - 1]?.join('\n') ?? String(n),
    }),
    // Looksulgude numbrid on JOONISE kõrval: selle read vastavad lehe ridadele, tekstiread mitte.
    lineNumberWidgetMarker.of((view, widget, block) => {
      if (!(widget instanceof BraceWidget)) return null;
      const b = findBlocks(view.state.doc.toString()).find(x => x.from === block.from || x.to === block.from);
      const nums = b && view.state.field(field)?.braces.get(b.from);
      return nums ? new NumbersMarker(nums.join('\n')) : null;
    }),
  ];
}
