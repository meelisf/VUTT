import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ZoomIn, ZoomOut, Maximize2, Download, LayoutGrid } from 'lucide-react';
import { LineBoxesIcon, PageEditorIcon } from './icons';
import LineFollowOverlay from './lineFollow/LineFollowOverlay';
import { useLineFollowSnapshot, useLineFollowToggle } from './lineFollow/lineFollowStore';
import { useLineFollowEnabled } from './lineFollow/useLineFollowEnabled';
import { useLineBoxes } from './lineFollow/useLineBoxes';
import { activeBox, focusOffset } from './lineFollow/focus';
import { fetchWithTimeout } from '../utils/fetchWithTimeout';
import { panOffsetForTop } from '../utils/imageViewerGeometry';
import { imageFadeStyle, FADE_OUT_MS } from '../utils/imageFadeTransition';

/** Hingamisruum juhtnuppude riba ja skaneeringu ülaserva vahel. */
const CONTROLS_GAP_PX = 8;

/**
 * Loeb OS-i liikumise-eelistuse. Väljaspool komponenti, et SSR-i/testide korral
 * puuduv `matchMedia` ei kukutaks renderdust.
 */
function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
}

/**
 * Väljast juhitud vaade (eksemplaride kõrvutus „suurendus koos"). Suhteline, sest
 * poolte pildid on eri pikslimõõduga: `scale` 1 = „mahub aknasse" (algväärtus),
 * `x`/`y` = nihe konteineri laiuse/kõrguse OSANA.
 */
export interface ViewState { scale: number; x: number; y: number }

interface ImageViewerProps {
  src: string;
  /** Antud → komponent on juhitud: rull, lohistamine ja nupud kutsuvad
   *  `onViewChange`-i, sisemist olekut ei muudeta ja src-i vahetus vaadet ei
   *  lähtesta. Puudub → käitumine nagu alati (töölaud). */
  view?: ViewState;
  onViewChange?: (v: ViewState) => void;
  pageNum?: number;
  /**
   * Jäta lehevahetuse fade vahele. Fade'i mõte on teha märkamatuks jäänud
   * pööre nähtavaks (vt `imageFadeTransition.ts`); ruudustikust lehe valimisel
   * on kasutaja valiku ise teinud ja ruudustiku sulgumine on omaette
   * tagasiside — seal on animatsioon üleliigne ja segav.
   */
  skipFade?: boolean;
  onGridView?: () => void;
  onNavigate?: (direction: 'prev' | 'next') => void;
  isAdmin?: boolean;
  onManage?: () => void;
  /** Rea järgimine pildil (#897): mõlemad antud (töölaud) → lüliti on saadaval. */
  workId?: string;
  /** Lehe pildi failinimi (kastide võti serveris). */
  imageFile?: string;
}

/** Automaatse fookusnihke kestus (ms). */
const FOCUS_TRANSITION_MS = 200;

/** Juhitud režiimi suurenduse piirid (kõrvutuse liugur 1–8). */
const CONTROLLED_MIN_SCALE = 0.5;
const CONTROLLED_MAX_SCALE = 8;

const ImageViewer: React.FC<ImageViewerProps> = ({ src, pageNum, skipFade = false, onGridView, onNavigate, isAdmin, onManage, view, onViewChange, workId, imageFile }) => {
  const [innerScale, setInnerScale] = useState(1);
  const [innerPosition, setInnerPosition] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const containerRef = useRef<HTMLDivElement>(null);
  const isHoveredRef = useRef(false);
  const imgRef = useRef<HTMLImageElement>(null);
  const controlsRef = useRef<HTMLDivElement>(null);
  const { t } = useTranslation('workspace');

  // Üks „praegune vaade" allikas ja üks kirjutaja: juhitud režiimis tuleb vaade
  // propist ja muutus läheb `onViewChange`-ile (px ↔ konteineri mõõdu osa).
  const controlled = view !== undefined;
  const boxSize = () => ({
    w: containerRef.current?.clientWidth || 1,
    h: containerRef.current?.clientHeight || 1,
  });
  const scale = controlled ? view.scale : innerScale;
  const position = controlled
    ? (() => { const b = boxSize(); return { x: view.x * b.w, y: view.y * b.h }; })()
    : innerPosition;
  const emit = (next: { scale?: number; pos?: { x: number; y: number } }) => {
    const b = boxSize();
    const pos = next.pos ?? position;
    onViewChange?.({ scale: next.scale ?? scale, x: pos.x / b.w, y: pos.y / b.h });
  };
  const setScale = (v: number | ((prev: number) => number)) => {
    if (!controlled) { setInnerScale(v); return; }
    emit({ scale: typeof v === 'function' ? v(scale) : v });
  };
  const setPosition = (p: { x: number; y: number }) => {
    if (!controlled) { setInnerPosition(p); return; }
    emit({ pos: p });
  };

  // Lehe vahetusel hoiab brauser <img>-is eelmise lehe dekodeeritud pilti kuni
  // uus on laetud. Tekst vahetub aga kohe, nii et vana skaneering jääks hetkeks
  // uue teksti kõrvale — segadusseajav. Seetõttu peidame pildi laadimise ajaks
  // ja näitame spinnerit.
  const [loadedSrc, setLoadedSrc] = useState<string | null>(null);
  const isImageLoading = !!src && src !== loadedSrc;
  const [showImageSpinner, setShowImageSpinner] = useState(false);

  // Lehe vahetuse dip: pilt sunnitakse korraks peitu, et eellaetud (seega
  // hetkeline) pööre oleks üldse märgatav. Vt `imageFadeTransition.ts` —
  // seotud PAGENUM-i, mitte laadimisolekuga. `false` esmasel renderdusel on
  // ohutu: pilt on siis niikuinii laadimisel, seega tulemus on tänasega sama.
  const [dipDone, setDipDone] = useState(false);
  const reducedMotion = prefersReducedMotion();

  // Refina, et dip sõltuks ainult lehenumbrist: lipu kustumine hiljem samal
  // lehel ei tohi uut dippi käivitada.
  const skipFadeRef = useRef(skipFade);
  skipFadeRef.current = skipFade;

  useEffect(() => {
    if (skipFadeRef.current) {
      setDipDone(true);
      return;
    }
    setDipDone(false);
    const timer = setTimeout(() => setDipDone(true), FADE_OUT_MS);
    return () => clearTimeout(timer);
  }, [pageNum]);

  const fade = imageFadeStyle({ imageLoading: isImageLoading, dipDone, reducedMotion, instant: skipFade });

  // Lehe vahetusel algab lugemine uue lehe algusest. Suurendustase jääb püsima
  // (sama suurendus järgmisel lehel on lappamisel kasulik), aga asend viiakse
  // ülaserva — muidu peaks kasutaja iga lehe alguses käsitsi üles kerima, sest
  // eelmisel lehel jäi ta lehe lõppu.
  const resetPanToTop = useCallback(() => {
    const img = imgRef.current;
    const container = containerRef.current;
    // Ainult juhtimata režiimis (juhitud vaadet src-i vahetus ei lähtesta).
    if (!img || !container) {
      setInnerPosition({ x: 0, y: 0 });
      return;
    }
    // Juhtnupud on pildi peal `absolute` ribana ja kataksid muidu skaneeringu
    // esimesed tekstiread. Mõõdame riba päris kõrguse, et nuppude lisandumine
    // ei jätaks arvutust vaikselt valeks.
    const controls = controlsRef.current;
    const topInset = controls ? controls.offsetTop + controls.offsetHeight + CONTROLS_GAP_PX : 0;
    setInnerPosition({ x: 0, y: panOffsetForTop(img.clientHeight, scale, container.clientHeight, topInset) });
  }, [scale]);

  // Iga src saab ülaserva-nihke täpselt ühe korra, et suurendamine või
  // uuesti-renderdus ei viskaks kasutajat lehe algusesse tagasi.
  const resetForSrcRef = useRef<string | null>(null);
  const handleImageLoaded = useCallback(() => {
    setLoadedSrc(src);
    if (resetForSrcRef.current === src) return;
    resetForSrcRef.current = src;
    // Juhitud vaade jääb lehevahetusel samaks (lappamine suurendatult sama rea peal).
    if (controlledRef.current) return;
    // rAF: paigutus peab olema arvutatud, enne kui clientHeight't loeme.
    requestAnimationFrame(resetPanToTop);
  }, [src, resetPanToTop]);

  const handleImageLoadedRef = useRef(handleImageLoaded);
  const controlledRef = useRef(controlled);
  controlledRef.current = controlled;
  handleImageLoadedRef.current = handleImageLoaded;

  // Vahemälust (nt eellaetud kõrvalleht) tulev pilt võib olla valmis juba enne
  // kui React onLoad-i külge jõuab panna — siis onLoad ei käivituks kunagi.
  useEffect(() => {
    const el = imgRef.current;
    if (el?.complete && el.naturalWidth > 0) handleImageLoadedRef.current();
  }, [src]);

  // Väike viivitus: eellaetud pilt jõuab kohale enne, nii et spinner ei vilgu
  // ühe kaadri jagu iga pöörde peal.
  useEffect(() => {
    if (!isImageLoading) {
      setShowImageSpinner(false);
      return;
    }
    const timer = setTimeout(() => setShowImageSpinner(true), 150);
    return () => clearTimeout(timer);
  }, [isImageLoading]);

  // ── Rea järgimine pildil (#897) ───────────────────────────────────────
  // Juhitud režiimis (kõrvutus) väljas — ei kakle `onViewChange`-iga.
  const lineFollowAllowed = useLineFollowEnabled();
  const [lineFollowToggle, setLineFollowToggle] = useLineFollowToggle();
  const lineFollowAvailable = lineFollowAllowed && !controlled && !!workId && !!imageFile;
  const following = lineFollowAvailable && lineFollowToggle;
  const followSnap = useLineFollowSnapshot();
  const { entry: lineEntry, settled: lineBoxesSettled } = useLineBoxes(workId, imageFile, src, following);
  // Lüliti on sees, aga sellel lehel kehtivaid kaste pole → tuhm nupp + vihje.
  const noLineBoxes = following && lineBoxesSettled && !lineEntry;
  const active = useMemo(
    () => (following && lineEntry && !isImageLoading
      ? activeBox(lineEntry, followSnap.docTexts, followSnap.curDocLine)
      : null),
    [following, lineEntry, isImageLoading, followSnap.docTexts, followSnap.curDocLine],
  );

  // Fookus käivitub AINULT aktiivse vöö muutusel — mitte suurenduse ega asendi
  // muutusel, et kasutaja lohistus/suum ei hüppaks tagasi. Muu loetakse refidest.
  const activeBand = active?.box ?? null;
  const bandKey = activeBand ? activeBand.join(',') : '';
  const activeBandRef = useRef(activeBand);
  activeBandRef.current = activeBand;
  const innerScaleRef = useRef(innerScale);
  innerScaleRef.current = innerScale;
  const [autoFocusing, setAutoFocusing] = useState(false);
  useEffect(() => {
    if (!bandKey || controlled) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // rAF: lehevahetusel registreerib pildi laadimine ülaserva-nihke rAF-i enne
    // seda effecti — fookus peab tulema pärast seda, muidu kirjutataks üle.
    const raf = requestAnimationFrame(() => {
      const band = activeBandRef.current;
      const img = imgRef.current, container = containerRef.current;
      if (!band || !img || !container) return;
      setAutoFocusing(true);
      setInnerPosition(pos => focusOffset({
        band,
        img: { w: img.clientWidth, h: img.clientHeight },
        container: { w: container.clientWidth, h: container.clientHeight },
        scale: innerScaleRef.current,
        pos,
      }));
      timer = setTimeout(() => setAutoFocusing(false), FOCUS_TRANSITION_MS);
    });
    return () => {
      cancelAnimationFrame(raf);
      if (timer) clearTimeout(timer);
    };
  }, [bandKey, controlled]);

  const wrapperTransition = isDragging
    ? 'none'
    : autoFocusing
      ? (reducedMotion ? 'none' : `transform ${FOCUS_TRANSITION_MS}ms ease-out`)
      : 'transform 0.1s ease-out';

  // Puuteekraani pinch-to-zoom ja drag tugi
  const touchStateRef = useRef<{
    lastDist: number;
    lastScale: number;
    lastCenter: { x: number; y: number };
    lastPos: { x: number; y: number };
    isTouching: boolean;
  }>({ lastDist: 0, lastScale: 1, lastCenter: { x: 0, y: 0 }, lastPos: { x: 0, y: 0 }, isTouching: false });

  useEffect(() => {
    if (!onNavigate) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!isHoveredRef.current) return;
      if (e.key === 'ArrowLeft') { e.preventDefault(); onNavigate('prev'); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); onNavigate('next'); }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onNavigate]);

  const handleZoom = (delta: number) => {
    if (controlled) {
      setScale(Math.max(CONTROLLED_MIN_SCALE, Math.min(CONTROLLED_MAX_SCALE, scale + delta)));
      return;
    }
    setScale(prev => Math.max(0.5, Math.min(5, prev + delta)));
  };

  const handleReset = () => {
    if (controlled) { onViewChange?.({ scale: 1, x: 0, y: 0 }); return; }
    setScale(1);
    setPosition({ x: 0, y: 0 });
  };

  const handleDownload = async () => {
    if (!src) return;
    try {
      const response = await fetchWithTimeout(src, { timeout: 30000 });
      if (!response.ok) throw new Error("Fetch failed");
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const rawFilename = src.split('/').pop() || 'image.jpg';
      const ext = rawFilename.includes('.') ? `.${rawFilename.split('.').pop()}` : '.jpg';
      const slug = src.split('/').at(-2) || '';
      const filename = pageNum && slug
        ? `${slug}_lk${String(pageNum).padStart(3, '0')}${ext}`
        : rawFilename;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch (e) {
      console.warn("Otse allalaadimine ebaõnnestus, avan uuel vahelehel.", e);
      window.open(src, '_blank');
    }
  };

  const handleMouseDown = (e: React.MouseEvent) => {
    setAutoFocusing(false);
    setIsDragging(true);
    setDragStart({ x: e.clientX - position.x, y: e.clientY - position.y });
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (isDragging) {
      setPosition({
        x: e.clientX - dragStart.x,
        y: e.clientY - dragStart.y
      });
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const handleWheel = (e: React.WheelEvent) => {
    // Simple wheel zoom
    const delta = -e.deltaY * 0.002;
    handleZoom(delta);
  }

  // Puuteekraani sündmuste käsitlejad
  const getTouchDist = (t1: React.Touch, t2: React.Touch) =>
    Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);

  const getTouchCenter = (t1: React.Touch, t2: React.Touch) => ({
    x: (t1.clientX + t2.clientX) / 2,
    y: (t1.clientY + t2.clientY) / 2,
  });

  const handleTouchStart = (e: React.TouchEvent) => {
    setAutoFocusing(false);
    const ts = touchStateRef.current;
    if (e.touches.length === 1) {
      // Ühe sõrmega lohistamine
      ts.isTouching = true;
      ts.lastCenter = { x: e.touches[0].clientX, y: e.touches[0].clientY };
      ts.lastPos = { ...position };
    } else if (e.touches.length === 2) {
      // Kahe sõrmega pinch
      ts.lastDist = getTouchDist(e.touches[0], e.touches[1]);
      ts.lastScale = scale;
      ts.lastCenter = getTouchCenter(e.touches[0], e.touches[1]);
      ts.lastPos = { ...position };
    }
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    e.preventDefault(); // Blokeeri brauseri vaikimisi scroll/zoom
    const ts = touchStateRef.current;

    if (e.touches.length === 1 && ts.isTouching) {
      // Ühe sõrmega lohistamine
      const dx = e.touches[0].clientX - ts.lastCenter.x;
      const dy = e.touches[0].clientY - ts.lastCenter.y;
      setPosition({ x: ts.lastPos.x + dx, y: ts.lastPos.y + dy });
    } else if (e.touches.length === 2) {
      const newDist = getTouchDist(e.touches[0], e.touches[1]);
      const newCenter = getTouchCenter(e.touches[0], e.touches[1]);

      // Skaala muutus
      const ratio = newDist / ts.lastDist;
      const dx = newCenter.x - ts.lastCenter.x;
      const dy = newCenter.y - ts.lastCenter.y;
      if (controlled) {
        emit({
          scale: Math.max(CONTROLLED_MIN_SCALE, Math.min(CONTROLLED_MAX_SCALE, ts.lastScale * ratio)),
          pos: { x: ts.lastPos.x + dx, y: ts.lastPos.y + dy },
        });
        return;
      }
      const newScale = Math.max(0.5, Math.min(5, ts.lastScale * ratio));
      setScale(newScale);

      // Panniga liikumine pinch ajal
      setPosition({ x: ts.lastPos.x + dx, y: ts.lastPos.y + dy });
    }
  };

  const handleTouchEnd = () => {
    touchStateRef.current.isTouching = false;
  };

  // Prevent default browser drag behavior on image
  const preventDrag = (e: React.DragEvent) => {
    e.preventDefault();
  }

  return (
    <div
      className="h-full w-full bg-slate-900 relative overflow-hidden flex flex-col select-none"
      onMouseEnter={() => { isHoveredRef.current = true; }}
      onMouseLeave={() => { isHoveredRef.current = false; }}
    >
      {/* Controls */}
      <div ref={controlsRef} className="absolute top-4 left-4 z-10 flex gap-2">
        <div className="bg-black/50 backdrop-blur-md rounded-lg p-1 flex gap-1 shadow-lg border border-white/10">
          <button
            onClick={() => handleZoom(0.25)}
            className="p-2 text-white hover:bg-white/20 rounded transition-colors"
            title={t('imageViewer.zoomIn')}
          >
            <ZoomIn size={20} />
          </button>
          <button
            onClick={() => handleZoom(-0.25)}
            className="p-2 text-white hover:bg-white/20 rounded transition-colors"
            title={t('imageViewer.zoomOut')}
          >
            <ZoomOut size={20} />
          </button>
          <button
            onClick={handleReset}
            className="p-2 text-white hover:bg-white/20 rounded transition-colors"
            title={t('imageViewer.resetView')}
          >
            <Maximize2 size={20} />
          </button>
          {onGridView && (
            <>
              <div className="w-px bg-white/20 mx-1"></div>
              <button
                onClick={onGridView}
                className="p-2 text-white hover:bg-white/20 rounded transition-colors"
                title={t('imageViewer.allPages')}
              >
                <LayoutGrid size={20} />
              </button>
            </>
          )}
          {isAdmin && onManage && (
            <button
              onClick={onManage}
              className="p-2 text-white hover:bg-white/20 rounded transition-colors"
              title={t('imageViewer.managePage')}
            >
              <PageEditorIcon size={20} />
            </button>
          )}
          <div className="w-px bg-white/20 mx-1"></div>
          {lineFollowAvailable && (
            <button
              onClick={() => setLineFollowToggle(!lineFollowToggle)}
              className={`p-2 rounded transition-colors ${lineFollowToggle ? 'bg-white/30 text-white hover:bg-white/40' : 'text-white hover:bg-white/20'} ${noLineBoxes ? 'opacity-50' : ''}`}
              title={noLineBoxes ? t('imageViewer.lineFollowNoBoxes') : t('imageViewer.lineFollow')}
              aria-label={noLineBoxes ? t('imageViewer.lineFollowNoBoxes') : t('imageViewer.lineFollow')}
              aria-pressed={lineFollowToggle}
            >
              <LineBoxesIcon size={20} />
            </button>
          )}
          <button
            onClick={handleDownload}
            className="p-2 text-white hover:bg-white/20 rounded transition-colors"
            title={t('imageViewer.downloadImage')}
          >
            <Download size={20} />
          </button>
        </div>
      </div>

      {/* Image Container */}
      <div
        ref={containerRef}
        className="flex-1 overflow-hidden flex items-center justify-center cursor-move"
        style={{ touchAction: 'none' }}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
        onWheel={handleWheel}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
      >
        <div
          style={{
            transform: `translate(${position.x}px, ${position.y}px) scale(${scale})`,
            transition: wrapperTransition,
            transformOrigin: 'center center'
          }}
          className="will-change-transform relative"
        >
          <img
            ref={imgRef}
            src={src}
            alt={t('imageViewer.facsimileAlt')}
            className="max-w-none shadow-2xl pointer-events-none"
            style={{
              maxHeight: '85vh',
              maxWidth: '85vw',
              opacity: fade.opacity,
              // Inline, mitte Tailwindi klass: väljumise ja sissetuleku kestus
              // erinevad, klassipaar seda ei väljenda.
              transition: `opacity ${fade.durationMs}ms ease-out`,
            }}
            onDragStart={preventDrag}
            onLoad={handleImageLoaded}
            // Vea korral lõpetame ootamise — muidu jääks spinner igaveseks
            // keerlema. Katkise pildi käsitleb <img> ise (alt-tekst).
            onError={() => setLoadedSrc(src)}
          />
          {following && <LineFollowOverlay band={activeBand} rowNumber={active?.rowNumber ?? null} />}
        </div>
      </div>

      {showImageSpinner && (
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-white/70" />
        </div>
      )}

      <div className="absolute bottom-4 right-4 text-white/50 text-xs pointer-events-none bg-black/20 px-2 py-1 rounded">
        {Math.round(scale * 100)}%
      </div>
    </div>
  );
};

export default ImageViewer;