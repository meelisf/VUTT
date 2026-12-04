/**
 * Rea järgimise esiletõst pildil (#897): tumendus + hägusa servaga vöö kursori
 * rea ümber ja reanumbri silt. Asub ImageViewer'i teisendatud ümbrises, seega
 * liigub ja suumib koos pildiga. Liikumine CSS transition'iga; `motion-reduce` → 0.
 */
import React, { useId } from 'react';
import type { Box } from './matchLines';

interface Props {
  band: Box | null;
  rowNumber: number | null;
}

/** Vöö varu: ±2 % pildi laiusest, ±35 % rea kõrgusest. */
const PAD_X = 0.02;
const PAD_Y = 0.35;

const LineFollowOverlay: React.FC<Props> = ({ band, rowNumber }) => {
  const id = useId().replace(/:/g, '');
  if (!band) return null;
  const [bx0, by0, bx1, by1] = band;
  const rowH = Math.max(by1 - by0, 0.001);
  const x0 = Math.max(0, bx0 - PAD_X);
  const x1 = Math.min(1, bx1 + PAD_X);
  const y0 = Math.max(0, by0 - PAD_Y * rowH);
  const y1 = Math.min(1, by1 + PAD_Y * rowH);
  const blur = rowH * 0.25;
  const maskId = `vutt-lf-mask-${id}`;
  const blurId = `vutt-lf-blur-${id}`;

  return (
    <>
      <svg
        className="absolute inset-0 w-full h-full pointer-events-none"
        viewBox="0 0 1 1"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <filter id={blurId} filterUnits="userSpaceOnUse" x="0" y="0" width="1" height="1">
            <feGaussianBlur stdDeviation={blur} />
          </filter>
          <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="1" height="1">
            <rect x="0" y="0" width="1" height="1" fill="white" />
            {/* Ühikruut teisendusega: transform on sujuvalt üleminev (x/y atribuudid ei ole) */}
            <g filter={`url(#${blurId})`}>
              <rect
                x="0" y="0" width="1" height="1" fill="black"
                className="transition-transform duration-200 ease-out motion-reduce:transition-none"
                style={{ transform: `translate(${x0}px, ${y0}px) scale(${x1 - x0}, ${y1 - y0})` }}
              />
            </g>
          </mask>
        </defs>
        <rect
          data-testid="line-follow-dim"
          x="0" y="0" width="1" height="1"
          fill="rgba(15,23,42,0.45)"
          mask={`url(#${maskId})`}
        />
      </svg>
      {rowNumber != null && (
        <div
          className="absolute pointer-events-none -translate-x-full -translate-y-1/2 pr-1 transition-[left,top] duration-200 ease-out motion-reduce:transition-none"
          style={{ left: `${x0 * 100}%`, top: `${((by0 + by1) / 2) * 100}%` }}
        >
          <span className="block rounded bg-slate-900/80 px-1 text-[10px] leading-4 font-semibold text-white tabular-nums">
            {rowNumber}
          </span>
        </div>
      )}
    </>
  );
};

export default LineFollowOverlay;
