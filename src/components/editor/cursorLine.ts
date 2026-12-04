/**
 * Kursori rida (#897) — ÜKS reegel redaktori esiletõstule (tekst + reanumber) ja
 * pildi vööle (`lineFollowStore`). CodeMirrori `highlightActiveLine(Gutter)` võtab
 * valiku pea rea; rea valimine (lohistus, kolmikklõps, Shift+Alla) lõpeb aga JÄRGMISE
 * rea alguses, nii et märgiti rida, mida kasutaja ei valinud.
 */
import { RangeSet, StateField, type EditorState, type Extension } from '@codemirror/state';
import { Decoration, EditorView, GutterMarker, gutterLineClass, type DecorationSet } from '@codemirror/view';

/** 1-põhine doc-rea number, mida kasutaja peab „oma reaks". */
export function cursorLineNumber(state: EditorState): number {
  const r = state.selection.main;
  const line = state.doc.lineAt(r.head);
  // Allapoole tehtud valik, mille pea on rea alguses: valitud on eelmine rida.
  if (!r.empty && r.head > r.anchor && r.head === line.from && line.number > 1) {
    return line.number - 1;
  }
  return line.number;
}

const lineDeco = Decoration.line({ class: 'cm-activeLine' });

class ActiveGutterMarker extends GutterMarker {
  elementClass = 'cm-activeLineGutter';
}
const gutterMarker = new ActiveGutterMarker();

interface CursorLineState {
  deco: DecorationSet;
  gutter: RangeSet<GutterMarker>;
}

function build(state: EditorState): CursorLineState {
  const from = state.doc.line(cursorLineNumber(state)).from;
  return {
    deco: Decoration.set([lineDeco.range(from)]),
    gutter: RangeSet.of([gutterMarker.range(from)]),
  };
}

const cursorLineField = StateField.define<CursorLineState>({
  create: build,
  update: (value, tr) => (tr.docChanged || tr.selection ? build(tr.state) : value),
  provide: (f) => [
    EditorView.decorations.from(f, (v) => v.deco),
    gutterLineClass.from(f, (v) => v.gutter),
  ],
});

/**
 * Asendab `highlightActiveLine()` + `highlightActiveLineGutter()`-i: samad klassid
 * (`.cm-activeLine`, `.cm-activeLineGutter`), aga rida tuleb `cursorLineNumber`-ist.
 * Ainult põhivalik — mitmikkursor on siin haruldane ja vöö järgib niikuinii ühte rida.
 */
export function cursorLineHighlight(): Extension {
  return cursorLineField;
}
