// Lehe tähistuse paneel (ADR 0070, spekk §3): alati nähtav, lohistatav, suletav.
// Katse 2026-10-16: rippmenüüs „peab valikut jahtima", paneel on mugavam.
// Lahti/kinni ja asukoht on brauseri mugavusseaded (localStorage, try/catch).
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import type { PageMarkKind } from '../../markup/vuttTags';
import type { PageMarkRefusal } from './pageMarkEdit';
import { useDraggablePanel } from './useDraggablePanel';

const OPEN_KEY = 'vutt_pagemark_palette';
const POS_KEY = 'vutt_pagemark_palette_pos';
// Kuvajärjekord (paneel + menüü) — lehe lugemise järjekord, mitte registri oma.
const PAGE_MARK_KINDS: readonly PageMarkKind[] = ['fw', 'rh', 'catch', 'sig'];
const KEY_OF: Record<PageMarkKind, string> = { fw: 'f', sig: 's', catch: 'c', rh: 'r' };
// Liigi toon — sama mis tekstis (.vutt-pm-* index.css-is).
const KIND_CLS: Record<PageMarkKind, string> = {
  fw: 'border-orange-200 bg-orange-50 text-orange-800 hover:bg-orange-100',
  sig: 'border-violet-200 bg-violet-50 text-violet-800 hover:bg-violet-100',
  catch: 'border-sky-200 bg-sky-50 text-sky-800 hover:bg-sky-100',
  rh: 'border-green-200 bg-green-50 text-green-800 hover:bg-green-100',
};
const DOT_CLS: Record<PageMarkKind, string> = {
  fw: 'bg-orange-400', sig: 'bg-violet-400', catch: 'bg-sky-400', rh: 'bg-green-400',
};

export function readPaletteOpen(): boolean {
  try { return localStorage.getItem(OPEN_KEY) !== '0'; } catch { return true; }
}
export function writePaletteOpen(open: boolean): void {
  try { localStorage.setItem(OPEN_KEY, open ? '1' : '0'); } catch { /* mugavusseade */ }
}
function useRefusal() {
  const { t } = useTranslation(['workspace']);
  const [msg, setMsg] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = useCallback((r: PageMarkRefusal | null) => {
    if (!r) return;
    setMsg(t(`editor.pageMarks.refused.${r}`));
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(null), 3000);
  }, [t]);
  return { msg, show };
}

interface PaletteProps {
  open: boolean;
  onClose: () => void;
  onApply: (k: PageMarkKind) => PageMarkRefusal | null;
  containerRef: RefObject<HTMLElement | null>;
}

export default function PageMarkPalette({ open, onClose, onApply, containerRef }: PaletteProps) {
  const { t } = useTranslation(['workspace']);
  const { panelRef, style, startDrag } = useDraggablePanel(POS_KEY, containerRef, open, { right: '14px', top: '6px' });
  const { msg, show } = useRefusal();

  if (!open) return null;
  return (
    <div ref={panelRef} data-testid="pagemark-palette" style={style}
      className="absolute z-10 flex items-center gap-1 rounded-md border border-gray-300 bg-white/95 px-1.5 py-1 text-xs shadow-sm">
      {/* Kompaktne: pealkiri ja liigi täisnimi on hõljukvihjes, nupul lühinimi. */}
      <span onPointerDown={startDrag} title={`${t('editor.pageMarks.title')} — ${t('editor.pageMarks.drag')}`}
        className="cursor-grab select-none px-0.5 text-[11px] text-gray-400">⠿</span>
      {PAGE_MARK_KINDS.map(k => (
        <button key={k} type="button" onMouseDown={e => { e.preventDefault(); show(onApply(k)); }}
          title={t(`editor.pageMarks.${k}`)} aria-label={t(`editor.pageMarks.${k}`)}
          className={`rounded border px-1.5 py-0.5 ${KIND_CLS[k]}`}>
          {t(`editor.pageMarks.short.${k}`)}<span className="ml-1 font-mono text-[10px] opacity-50">{KEY_OF[k]}</span>
        </button>
      ))}
      <button type="button" onMouseDown={e => { e.preventDefault(); onClose(); }} title={t('editor.pageMarks.close')}
        className="px-1 text-gray-400 hover:text-gray-700"><X size={13} /></button>
      {msg && <span role="status" className="absolute left-0 top-full mt-1 whitespace-nowrap rounded bg-amber-50 px-2 py-0.5 text-[11px] text-amber-800 shadow-sm">{msg}</span>}
    </div>
  );
}

interface MenuProps {
  anchor: { left: number; top: number };
  onApply: (k: PageMarkKind) => PageMarkRefusal | null;
  onClose: () => void;
}

// Ctrl/⌘+Shift+F menüü kursori juures: täht (f s c r) või nooled + Enter, Esc sulgeb.
export function PageMarkMenu({ anchor, onApply, onClose }: MenuProps) {
  const { t } = useTranslation(['workspace']);
  const [active, setActive] = useState(0);
  const { msg, show } = useRefusal();
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Pelgalt muuteklahv (Shift jne) ei tee midagi. Muuteklahviga kombinatsioon
      // (Ctrl+S, Ctrl+C) ja muu klahv sulgevad menüü ning jõuavad edasi — menüü ei
      // tohi neelata salvestust ega trükkimist.
      if (['Shift', 'Control', 'Meta', 'Alt'].includes(e.key)) return;
      if (e.ctrlKey || e.metaKey || e.altKey) { onClose(); return; }
      const byKey = PAGE_MARK_KINDS.find(k => KEY_OF[k] === e.key.toLowerCase());
      let handled = true;
      if (byKey) { const r = onApply(byKey); show(r); if (!r) onClose(); }
      else if (e.key === 'ArrowDown') setActive(a => (a + 1) % PAGE_MARK_KINDS.length);
      else if (e.key === 'ArrowUp') setActive(a => (a + PAGE_MARK_KINDS.length - 1) % PAGE_MARK_KINDS.length);
      else if (e.key === 'Enter') { const r = onApply(PAGE_MARK_KINDS[active]); show(r); if (!r) onClose(); }
      else if (e.key === 'Escape') onClose();
      else { handled = false; onClose(); }
      if (handled) { e.preventDefault(); e.stopPropagation(); }
    };
    // Klõps menüüst väljas sulgeb (nt tagasi teksti või kommentaari kasti).
    const onDown = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) onClose();
    };
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('mousedown', onDown, true);
    return () => {
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('mousedown', onDown, true);
    };
  }, [active, onApply, onClose, show]);
  return (
    <div ref={menuRef} role="menu" style={{ left: anchor.left, top: anchor.top }}
      className="fixed z-[1250] min-w-[220px] rounded-md border border-gray-300 bg-white p-1 text-xs shadow-lg">
      <div className="px-2 pb-1 pt-0.5 text-[11px] text-gray-400">{t('editor.pageMarks.title')}</div>
      {PAGE_MARK_KINDS.map((k, i) => (
        <div key={k} role="menuitem" onMouseDown={e => { e.preventDefault(); const r = onApply(k); show(r); if (!r) onClose(); }}
          className={`flex cursor-pointer justify-between gap-4 rounded px-2 py-1 ${i === active ? 'bg-indigo-50' : 'hover:bg-indigo-50'}`}>
          <span className="flex items-center gap-1.5"><span className={`h-2 w-2 rounded-sm ${DOT_CLS[k]}`} />{t(`editor.pageMarks.${k}`)}</span><span className="font-mono text-gray-400">{KEY_OF[k]}</span>
        </div>
      ))}
      {msg && <div role="status" className="px-2 py-1 text-[11px] text-amber-800">{msg}</div>}
    </div>
  );
}
