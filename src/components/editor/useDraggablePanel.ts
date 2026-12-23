// Redaktori kasti sees lohistatav paneel (lehe tähistus, tabel): asukoht on brauseri
// mugavusseade (localStorage) ja klammerdatakse kasti piiridesse.
import { useCallback, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from 'react';

interface Pos { x: number; y: number }
function readPos(key: string): Pos | null {
  try {
    const v = JSON.parse(localStorage.getItem(key) || 'null');
    return v && typeof v.x === 'number' && typeof v.y === 'number' ? v : null;
  } catch { return null; }
}

export function useDraggablePanel(
  key: string, containerRef: RefObject<HTMLElement | null>, open: boolean, fallback: CSSProperties,
) {
  const panelRef = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<Pos | null>(() => readPos(key));

  const clamp = useCallback((x: number, y: number) => {
    const box = containerRef.current;
    const pal = panelRef.current;
    const maxX = Math.max(0, (box?.clientWidth ?? 0) - (pal?.offsetWidth ?? 0));
    const maxY = Math.max(0, (box?.clientHeight ?? 0) - (pal?.offsetHeight ?? 0));
    return { x: Math.min(Math.max(0, x), maxX), y: Math.min(Math.max(0, y), maxY) };
  }, [containerRef]);

  // Salvestatud asukoht võib olla kitsama kasti jaoks liiga suur — klammerda kohe.
  useLayoutEffect(() => {
    if (pos) {
      const c = clamp(pos.x, pos.y);
      if (c.x !== pos.x || c.y !== pos.y) setPos(c);
    }
  }, [pos, clamp, open]);

  const startDrag = (e: React.PointerEvent) => {
    e.preventDefault();
    const pal = panelRef.current;
    if (!pal) return;
    const start = { px: e.clientX, py: e.clientY, x: pal.offsetLeft, y: pal.offsetTop };
    const move = (ev: PointerEvent) => setPos(clamp(start.x + ev.clientX - start.px, start.y + ev.clientY - start.py));
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      try { localStorage.setItem(key, JSON.stringify({ x: pal.offsetLeft, y: pal.offsetTop })); } catch { /* mugavusseade */ }
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
  };

  const style: CSSProperties = pos ? { left: `${pos.x}px`, top: `${pos.y}px` } : fallback;
  return { panelRef, style, startDrag };
}
