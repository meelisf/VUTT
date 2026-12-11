/**
 * Joonlaud pildil (#897): joon üle pildi laiuse, lohistatav keskelt (nihe) ja otstest
 * (kalle, teine ots jääb paigale). Asub ImageViewer'i teisendatud ümbrises, seega
 * liigub ja suumib koos pildiga; pidemed skaleeritakse tagasi, et jääksid ekraanil
 * sama suureks.
 *
 * Lohistus EI tohi käivitada pildi panoraamimist: ImageViewer kuulab konteineril
 * `mousedown`/`touchstart`-i, seepärast peatatakse need siin eraldi (pointerdown'i
 * peatamine ei peata hiljem tulevat mousedown'i).
 */
import React, { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { level, moveHandle, shift, yAt, type Ruler } from './rulerGeometry';

interface Props {
  ruler: Ruler;
  onChange: (r: Ruler) => void;
  /** Pildi element: kliendi koordinaadid → normaliseeritud (getBoundingClientRect sisaldab teisendust). */
  imgRef: React.RefObject<HTMLImageElement | null>;
  /** Pildi laius / kõrgus (kalde piir pikslites). */
  aspect: number;
  /** ImageViewer'i suurendus — pidemete tagasiskaleerimiseks. */
  scale: number;
  /** Pidemete x (normaliseeritud): pildi NÄHTAVA osa servades, et suurendusel ei kaoks. */
  handleX: [number, number];
}

type Grip = 'line' | 'left' | 'right';

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

const RulerOverlay: React.FC<Props> = ({ ruler, onChange, imgRef, aspect, scale, handleX }) => {
  const { t } = useTranslation('workspace');
  const rulerRef = useRef(ruler);
  rulerRef.current = ruler;

  const normY = (clientY: number): number | null => {
    const r = imgRef.current?.getBoundingClientRect();
    if (!r || r.height === 0) return null;
    return (clientY - r.top) / r.height;
  };

  const startDrag = (grip: Grip) => (e: React.PointerEvent) => {
    e.stopPropagation();
    e.preventDefault();
    const y0 = normY(e.clientY);
    if (y0 === null) return;
    const start = rulerRef.current;
    // Pidemete asukoht lohistuse alguse seisust (vaade lohistuse ajal ei liigu).
    const [hl, hr] = handleX;
    const hx = grip === 'left' ? hl : hr;
    const ox = grip === 'left' ? hr : hl;
    // Haarde nihe pidemepunktist: joon ei hüppa kursori alla.
    const grab = grip === 'line' ? 0 : y0 - yAt(start, hx);
    const move = (ev: PointerEvent) => {
      const y = normY(ev.clientY);
      if (y === null) return;
      onChange(grip === 'line'
        ? shift(start, y - y0)
        : moveHandle(start, hx, ox, y - grab, aspect));
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };

  const yl = yAt(ruler, 0);
  const yr = yAt(ruler, 1);
  const inv = 1 / Math.max(scale, 0.01);

  const handle = (side: 'left' | 'right') => (
    <div
      data-testid={`ruler-handle-${side}`}
      role="slider"
      aria-label={t('imageViewer.rulerTilt')}
      aria-valuenow={Math.round(yAt(ruler, side === 'left' ? handleX[0] : handleX[1]) * 1000) / 10}
      title={t('imageViewer.rulerTilt')}
      onPointerDown={startDrag(side)}
      onMouseDown={stop}
      onTouchStart={stop}
      onDoubleClick={(e) => { e.stopPropagation(); onChange(level(rulerRef.current)); }}
      className="absolute w-4 h-4 rounded-full bg-white border-2 border-indigo-700 shadow cursor-ns-resize touch-none"
      style={{
        left: `${(side === 'left' ? handleX[0] : handleX[1]) * 100}%`,
        top: `${yAt(ruler, side === 'left' ? handleX[0] : handleX[1]) * 100}%`,
        transform: `translate(-50%, -50%) scale(${inv})`,
      }}
    />
  );

  return (
    <div className="absolute inset-0 pointer-events-none" data-testid="ruler">
      <svg className="absolute inset-0 w-full h-full overflow-visible" viewBox="0 0 1 1"
        preserveAspectRatio="none" aria-hidden="true">
        {/* `non-scaling-stroke` ei arvesta ümbrise CSS-suurendust → paksus jagatakse `scale`-iga.
            Värv = aktiivse rea teksti toon (index.css `.vutt-active-line`). Hele ääris: paistab ka tindil. */}
        <line x1={0} y1={yl} x2={1} y2={yr} stroke="rgba(255,255,255,0.85)" strokeWidth={4 * inv}
          vectorEffect="non-scaling-stroke" />
        <line x1={0} y1={yl} x2={1} y2={yr} stroke="#4338ca" strokeWidth={2 * inv}
          vectorEffect="non-scaling-stroke" />
        {/* haaratav ala: nähtamatu, paksem kui joon */}
        <line data-testid="ruler-line" x1={0} y1={yl} x2={1} y2={yr} stroke="transparent" strokeWidth={14 * inv}
          vectorEffect="non-scaling-stroke" pointerEvents="stroke" className="cursor-ns-resize"
          onPointerDown={startDrag('line')} onMouseDown={stop} onTouchStart={stop}>
          <title>{t('imageViewer.rulerMove')}</title>
        </line>
      </svg>
      <div className="pointer-events-auto">
        {handle('left')}
        {handle('right')}
      </div>
    </div>
  );
};

export default RulerOverlay;
