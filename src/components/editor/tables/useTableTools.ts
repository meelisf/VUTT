// Tabeli paneeli olek ja toimingud (ADR 0096). Paneel ilmub ise, kui kursor on tabelis või
// looksulgudes; sulgemine kehtib kuni kursor sealt lahkub.
import { useCallback, useEffect, useState, type MutableRefObject } from 'react';
import type { EditorView } from '@codemirror/view';
import { breakLine, dispatchResult, runTableOp, type TableContext } from './TableExtension';
import type { TableAction, TableOutcome } from './TablePalette';
import { addBraceSign, makeBrace, makeTable } from './tableModel';

export function useTableTools(viewRef: MutableRefObject<EditorView | null>, context: TableContext, readOnly: boolean) {
  const [open, setOpen] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  useEffect(() => { if (!context) setDismissed(false); }, [context]);
  const visible = open || (context !== null && !dismissed);

  const close = useCallback(() => { setOpen(false); setDismissed(true); }, []);
  const toggle = useCallback(() => {
    if (visible) close();
    else { setOpen(true); setDismissed(false); }
  }, [visible, close]);

  const run = useCallback((a: TableAction): TableOutcome => {
    const view = viewRef.current;
    if (!view || readOnly) return null;
    const text = view.state.doc.toString();
    const { from, to, head } = view.state.selection.main;
    let refused;
    let info = {};
    if (a.kind === 'op') refused = runTableOp(view, a.op);
    else if (a.kind === 'break') refused = breakLine(view);
    else if (a.kind === 'sign') refused = dispatchResult(view, addBraceSign(text, head, a.sign));
    else if (a.kind === 'brace') refused = dispatchResult(view, makeBrace(text, from, to));
    else {
      const r = makeTable(text, from, to);
      refused = dispatchResult(view, r);
      if (r.ok) info = { names: r.names, sums: r.sums };
    }
    view.focus();
    return { ...info, refused: refused ?? undefined };
  }, [readOnly, viewRef]);

  return { visible, close, toggle, run };
}
