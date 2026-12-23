// Tabeli paneel (ADR 0096): sama lohistatav paneel mis lehe tähistusel. Väljaspool tabelit
// pakub loomist, tabelis ja looksulgudes nende toiminguid.
import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { useDraggablePanel } from '../useDraggablePanel';
import type { TableOp, TableRefusal } from './tableModel';
import type { TableContext } from './TableExtension';

export type TableAction =
  | { kind: 'op'; op: TableOp } | { kind: 'table' }
  | { kind: 'break' } | { kind: 'brace' } | { kind: 'sign'; sign: '{' | '}' };
/** Vastus kuvamiseks: keeldumise põhjus või nimetuste/summade arv. */
export type TableOutcome = { refused?: TableRefusal; names?: number; sums?: number } | null;

interface Props {
  open: boolean;
  context: TableContext;
  onAction: (a: TableAction) => TableOutcome;
  onClose: () => void;
  containerRef: RefObject<HTMLElement | null>;
}

export default function TablePalette({ open, context, onAction, onClose, containerRef }: Props) {
  const { t } = useTranslation(['workspace']);
  const { panelRef, style, startDrag } = useDraggablePanel('vutt_table_palette_pos', containerRef, open, { right: '14px', top: '42px' });
  const [msg, setMsg] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const run = useCallback((a: TableAction) => {
    const r = onAction(a);
    const text = r?.refused ? t(`editor.tables.refused.${r.refused}`)
      : r?.names !== undefined && r.names !== r.sums ? t('editor.tables.mismatch', { names: r.names, sums: r.sums }) : null;
    window.clearTimeout(timer.current);
    setMsg(text);
    if (text) timer.current = window.setTimeout(() => setMsg(null), 6000);
  }, [onAction, t]);

  if (!open) return null;
  const btn = (id: string, label: ReactNode, a: TableAction, danger = false) => (
    <button key={id} type="button" onMouseDown={e => { e.preventDefault(); run(a); }}
      title={t(`editor.tables.${id}`)} aria-label={t(`editor.tables.${id}`)}
      className={`min-w-[24px] rounded border border-gray-200 px-1.5 py-0.5 ${danger ? 'text-red-600 hover:bg-red-50' : 'text-gray-700 hover:bg-gray-100'}`}>{label}</button>
  );
  const op = (o: TableOp, label: ReactNode, danger = false) => btn(o, label, { kind: 'op', op: o }, danger);
  const group = (name: string, items: ReactNode) => (
    <div className="flex items-center gap-1"><span className="text-[11px] text-gray-500">{t(`editor.tables.groups.${name}`)}</span>{items}</div>
  );
  return (
    <div ref={panelRef} data-testid="table-palette" style={style}
      className="absolute z-10 flex items-start gap-1 rounded-md border border-gray-300 bg-white/95 px-1.5 py-1 text-xs shadow-sm">
      <span onPointerDown={startDrag} title={`${t('editor.tables.title')} — ${t('editor.pageMarks.drag')}`}
        className="cursor-grab select-none px-0.5 py-0.5 text-[11px] text-gray-400">⠿</span>
      {context === 'tab' && (
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {group('row', <>{op('rowBelow', '+')}{op('rowDelete', '−', true)}</>)}
            {group('col', <>{op('colLeft', '←+')}{op('colRight', '+→')}{op('colDelete', '−', true)}</>)}
            {group('cell', btn('cellBreak', '↵', { kind: 'break' }))}
            {group('shift', <>{op('shiftUp', '↑')}{op('shiftDown', '↓')}</>)}
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {op('split', t('editor.tables.short.split'))}
            {op('mergeNext', t('editor.tables.short.mergeNext'))}
            {op('toggleSpan', t('editor.tables.short.toggleSpan'))}
            {op('unwrap', t('editor.tables.short.unwrap'))}
            {op('textAfter', t('editor.tables.short.textAfter'))}
          </div>
        </div>
      )}
      {context === 'brace' && (
        <div className="flex items-center gap-1">
          {btn('signOpen', '{', { kind: 'sign', sign: '{' })}
          {btn('signClose', '}', { kind: 'sign', sign: '}' })}
          {btn('braceInner', t('editor.tables.short.brace'), { kind: 'brace' })}
          {op('unwrap', t('editor.tables.short.unwrap'))}
          {op('textAfter', t('editor.tables.short.textAfter'))}
        </div>
      )}
      {context === null && (
        <div className="flex items-center gap-1">
          {btn('table', t('editor.tables.short.table'), { kind: 'table' })}
          {btn('brace', t('editor.tables.short.brace'), { kind: 'brace' })}
        </div>
      )}
      <button type="button" onMouseDown={e => { e.preventDefault(); onClose(); }} title={t('editor.pageMarks.close')}
        className="px-1 py-0.5 text-gray-400 hover:text-gray-700"><X size={13} /></button>
      {msg && <span role="status" className="absolute right-0 top-full mt-1 whitespace-nowrap rounded bg-amber-50 px-2 py-0.5 text-[11px] text-amber-800 shadow-sm">{msg}</span>}
    </div>
  );
}
