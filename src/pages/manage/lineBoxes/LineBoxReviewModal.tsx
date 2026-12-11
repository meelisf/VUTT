import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { useUser } from '../../../contexts/UserContext';
import { useNotify } from '../../../contexts/FeedbackContext';
import { ApiError } from '../../../services/apiClient';
import {
  getPageLineBoxes, reviewLineBoxes, type LineBoxEntry, type LineBoxPageState,
} from '../../../services/lineBoxApi';
import { sha256OfUrl } from '../../../components/lineFollow/imageHash';
import { UndoIcon } from '../../../components/icons';
import { type Box, moveCorner, pickRowAt } from './boxEdit';
import {
  type TrialRecord, appendTrialRecord, clearTrialLog, readTrialLog, trialLogTsv,
} from './trialLog';

/**
 * Reakastide ülevaatus (#897, spekk `2026-12-10-reakastide-ulevaatus-design.md` §4):
 * pilt + kastid kontuurina, kõrval lehe tekst ridade kaupa; klõps real või kastil valib
 * rea, valitud kasti saab kohendada vasakust ülanurgast ja paremast alanurgast.
 * Kastid joonistatakse ainult siis, kui KUVATUD pildi räsi klapib kirje räsiga
 * (sama URL-i baitidest, mida `<img>` näitab) — muidu „pilt on muutunud".
 *
 * KATSEVERSIOON (ajamõõtmine): kohendusi server veel vastu ei võta. Kohendatud leht
 * + Sobib EI saada serverisse midagi (server märgiks sobivaks kohendamata kastid) —
 * otsus, aeg ja uued kastid lähevad ainult kohalikku logisse (`trialLog.ts`).
 */
interface Props {
  workId: string;
  /** Ülevaatuse kandidaadid lehe järjekorras (kutsuja on `missing` välja filtreerinud). */
  files: string[];
  imageUrlOf: (file: string) => string;
  /** Lehe olek koondvaates; filter „ainult üle vaatamata" vajab seda. */
  states?: Record<string, LineBoxPageState>;
  onClose: () => void;
  onReviewed: (file: string, state: 'ok' | 'bad') => void;
}

type View =
  | { kind: 'loading' }
  | { kind: 'none' }            // tuvastust pole
  | { kind: 'changed' }         // aegunud kirje või räsi ei klapi
  | { kind: 'error' }
  | { kind: 'ready'; entry: LineBoxEntry };

const PENDING: LineBoxPageState[] = ['unreviewed', 'incomplete'];

export default function LineBoxReviewModal({ workId, files, imageUrlOf, states, onClose, onReviewed }: Props) {
  const { t } = useTranslation(['workspace', 'common']);
  const { authToken } = useUser();
  const notify = useNotify();

  const [onlyPending, setOnlyPending] = useState(!!states);
  // Kohalik ülekirjutus: ülevaadatud leht langeb filtrist välja ka enne koondvaate uuendust.
  const [local, setLocal] = useState<Record<string, LineBoxPageState>>({});
  const [index, setIndex] = useState(0);
  const [view, setView] = useState<View>({ kind: 'loading' });
  const [reloadNonce, setReloadNonce] = useState(0);
  const [busy, setBusy] = useState(false);
  // Valitud rida (indeks kirje `rows`-is) ja selle lehe kohendused.
  const [selected, setSelected] = useState<number | null>(null);
  const [edits, setEdits] = useState<Record<number, Box>>({});
  const [trialLog, setTrialLog] = useState<TrialRecord[]>(() => readTrialLog());
  const shownAt = useRef<number>(0);
  // Lohistuse järel tuleb `click` ühisele esivanemale (pildikastile) — see ei tohi valikut vahetada.
  const justDragged = useRef(false);
  const imgBoxRef = useRef<HTMLDivElement>(null);
  const textPaneRef = useRef<HTMLDivElement>(null);

  const list = useMemo(() => {
    if (!onlyPending || !states) return files;
    return files.filter((f) => PENDING.includes(local[f] ?? states[f]));
  }, [files, states, local, onlyPending]);

  const safeIndex = Math.min(index, Math.max(list.length - 1, 0));
  const file = list[safeIndex];

  useEffect(() => {
    if (!file || !authToken) return;
    let cancelled = false;
    setView({ kind: 'loading' });
    setSelected(null);
    setEdits({});
    (async () => {
      try {
        const [res, hash] = await Promise.all([
          getPageLineBoxes(workId, file, authToken),
          // Räsi tõrge → veavaade (catch all), MITTE „pilt muutunud": see
          // suunaks asjatult makstud uuele tuvastusele. „Muutunud" = ainult
          // edukalt arvutatud ja erinev räsi.
          sha256OfUrl(imageUrlOf(file)),
        ]);
        if (cancelled) return;
        if (res === null) setView({ kind: 'none' });
        else if ('stale' in res) setView({ kind: 'changed' });
        else if (hash !== res.image_sha256) setView({ kind: 'changed' });
        else {
          shownAt.current = Date.now();
          setView({ kind: 'ready', entry: res });
        }
      } catch {
        if (!cancelled) setView({ kind: 'error' });
      }
    })();
    return () => { cancelled = true; };
    // imageUrlOf on kutsuja inline-funktsioon; võti on fail + uuestilaadimine.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workId, file, authToken, reloadNonce]);

  const entry = view.kind === 'ready' ? view.entry : null;
  const boxes: (Box | null)[] = useMemo(
    () => (entry ? entry.rows.map((r, i) => edits[i] ?? r.box) : []), [entry, edits]);
  const edited = Object.keys(edits).length > 0;
  const canOk = !!entry && entry.complete && !busy;
  const canBad = !!entry && !busy;

  const record = useCallback((decision: TrialRecord['decision']) => {
    if (!entry || !file) return;
    setTrialLog(appendTrialRecord({
      at: new Date().toISOString(), work_id: workId, file, entry_id: entry.entry_id,
      seconds: Math.round((Date.now() - shownAt.current) / 100) / 10,
      rows: entry.rows.length, decision, edits,
    }));
  }, [entry, file, workId, edits]);

  const advance = useCallback(() => {
    // Filtris langeb leht loendist välja ja indeks osutab juba järgmisele.
    if (!onlyPending || !states) setIndex((i) => Math.min(i + 1, files.length - 1));
  }, [onlyPending, states, files.length]);

  const review = useCallback(async (state: 'ok' | 'bad') => {
    if (!entry || !file || !authToken || busy) return;
    if (state === 'ok' && !entry.complete) return;
    if (state === 'ok' && edited) {
      // Katseversioon: kohendusi ei saa veel salvestada → serverisse midagi ei lähe.
      record('ok_edited');
      setLocal((m) => ({ ...m, [file]: 'ok' }));
      advance();
      return;
    }
    setBusy(true);
    try {
      await reviewLineBoxes(workId, authToken, { file, entry_id: entry.entry_id, state });
      record(state);
      setLocal((m) => ({ ...m, [file]: state }));
      onReviewed(file, state);
      advance();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        notify(t('manage.lineBoxes.review.conflict'), 'warning');
        setReloadNonce((n) => n + 1);
      } else {
        notify(t('manage.lineBoxes.review.error'));
      }
    } finally {
      setBusy(false);
    }
  }, [entry, file, authToken, busy, edited, workId, onReviewed, advance, record, notify, t]);

  const selectStep = useCallback((delta: number) => {
    if (!entry || entry.rows.length === 0) return;
    setSelected((s) => {
      const next = s === null ? (delta > 0 ? 0 : entry.rows.length - 1) : s + delta;
      return Math.min(Math.max(next, 0), entry.rows.length - 1);
    });
  }, [entry]);

  // useLayoutEffect, MITTE useEffect (#912): kuular peab vahetuma SAMAS commit'is,
  // kus kastid ja lubatud nupud ekraanile tulevad. Passiivne effect jookseb React 19-s
  // hiljem eraldi ülesandena ja selle akna sees jõudis klahv vana `review`-ni
  // (`entry === null` → vaikne return, ülevaatust ei saadetud).
  useLayoutEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Kinnihoitud klahv, muuteklahviga kombinatsioon (Ctrl+1 = brauseri sakk)
      // ja sisestusväljas trükkimine ei tohi ülevaatust saata.
      if (e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))) return;
      if (e.key === 'Escape') onClose();
      else if (e.key === '1') void review('ok');
      else if (e.key === '2') void review('bad');
      else if (e.key === 'ArrowLeft') setIndex(Math.max(safeIndex - 1, 0));
      else if (e.key === 'ArrowRight') setIndex(Math.min(safeIndex + 1, list.length - 1));
      else if (e.key === 'ArrowUp') { e.preventDefault(); selectStep(-1); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); selectStep(1); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [review, onClose, safeIndex, list.length, selectStep]);

  // Valitud rida tekstipaanil nähtavale (klõps kastil / nooleklahv).
  useEffect(() => {
    if (selected === null) return;
    textPaneRef.current?.querySelector(`[data-row="${selected}"]`)
      ?.scrollIntoView?.({ block: 'nearest' });
  }, [selected]);

  /** Kliendi koordinaadid → normaliseeritud pildi koordinaadid. */
  const toNorm = (clientX: number, clientY: number): [number, number] | null => {
    const r = imgBoxRef.current?.getBoundingClientRect();
    if (!r || r.width === 0 || r.height === 0) return null;
    return [(clientX - r.left) / r.width, (clientY - r.top) / r.height];
  };

  const onImageClick = (e: React.MouseEvent) => {
    if (justDragged.current) { justDragged.current = false; return; }
    const p = toNorm(e.clientX, e.clientY);
    if (!p) return;
    setSelected(pickRowAt(boxes, p[0], p[1], selected));
  };

  const startDrag = (corner: 'tl' | 'br') => (e: React.PointerEvent) => {
    if (selected === null) return;
    const base = boxes[selected];
    if (!base) return;
    e.preventDefault();
    e.stopPropagation();
    const row = selected;
    let current = base;
    const move = (ev: PointerEvent) => {
      const p = toNorm(ev.clientX, ev.clientY);
      if (!p) return;
      current = moveCorner(current, corner, p[0], p[1]);
      justDragged.current = true;
      setEdits((m) => ({ ...m, [row]: current }));
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const resetRow = (i: number) => setEdits((m) => {
    const next = { ...m };
    delete next[i];
    return next;
  });

  const copyLog = async () => {
    const withEdits = trialLog.filter((r) => Object.keys(r.edits).length > 0);
    const text = trialLogTsv(trialLog)
      + (withEdits.length ? `\n\n${JSON.stringify(withEdits)}` : '');
    try {
      await navigator.clipboard.writeText(text);
      notify(t('manage.lineBoxes.review.trial.copied'), 'success');
    } catch {
      notify(t('manage.lineBoxes.review.trial.copyError'));
    }
  };

  const message = view.kind === 'changed' ? t('manage.lineBoxes.review.changed')
    : view.kind === 'none' ? t('manage.lineBoxes.review.none')
    : view.kind === 'error' ? t('manage.lineBoxes.review.loadError')
    : view.kind === 'loading' ? t('manage.lineBoxes.review.loading') : null;

  const avg = trialLog.length
    ? Math.round(trialLog.reduce((s, r) => s + r.seconds, 0) / trialLog.length) : 0;
  const selBox = selected !== null ? boxes[selected] : null;

  return (
    <div className="fixed inset-0 z-[1300] bg-black/70 flex flex-col" role="dialog" aria-modal="true">
      <div className="flex items-center justify-between gap-3 px-4 py-2 bg-white border-b border-gray-200">
        <div className="text-sm text-gray-700">
          {t('manage.lineBoxes.review.title')}
          {file && <span className="ml-2 text-gray-500">{file} ({safeIndex + 1} / {list.length})</span>}
        </div>
        <div className="flex items-center gap-4">
          <span className="text-xs text-gray-500" data-testid="trial-summary">
            {t('manage.lineBoxes.review.trial.summary', { count: trialLog.length, avg })}
          </span>
          {trialLog.length > 0 && (
            <>
              <button type="button" onClick={() => void copyLog()}
                className="text-xs text-indigo-600 hover:text-indigo-800">
                {t('manage.lineBoxes.review.trial.copy')}
              </button>
              <button type="button" onClick={() => { clearTrialLog(); setTrialLog([]); }}
                className="text-xs text-gray-500 hover:text-red-600">
                {t('manage.lineBoxes.review.trial.clear')}
              </button>
            </>
          )}
          {states && (
            <label className="flex items-center gap-1 text-xs text-gray-600">
              <input type="checkbox" checked={onlyPending}
                onChange={(e) => { setOnlyPending(e.target.checked); setIndex(0); }} />
              {t('manage.lineBoxes.review.onlyPending')}
            </label>
          )}
          <button type="button" onClick={onClose} aria-label={t('common:buttons.close')}
            className="p-1 text-gray-500 hover:text-gray-800"><X size={18} /></button>
        </div>
      </div>

      <div className="flex-1 min-h-0 flex">
        <div className="flex-1 min-w-0 flex items-center justify-center p-4">
          {!file ? (
            <div className="text-white text-sm">{t('manage.lineBoxes.review.empty')}</div>
          ) : (
            <div ref={imgBoxRef} className="relative max-h-full max-w-full inline-block select-none"
              onClick={entry ? onImageClick : undefined}>
              <img src={imageUrlOf(file)} alt={file} draggable={false}
                className="block max-h-[calc(100vh-9rem)] max-w-full" />
              {entry && (
                <svg viewBox="0 0 1 1" preserveAspectRatio="none"
                  className="absolute inset-0 w-full h-full pointer-events-none">
                  {boxes.map((b, i) => b && (
                    <rect key={i} data-testid="line-box-rect" data-selected={i === selected || undefined}
                      x={b[0]} y={b[1]} width={b[2] - b[0]} height={b[3] - b[1]}
                      fill={i === selected ? 'rgba(250,204,21,0.18)' : 'none'}
                      stroke={i === selected ? '#dc2626'
                        : edits[i] ? '#16a34a'
                        : entry.rows[i].kind === 'marg' ? '#d97706' : '#4f46e5'}
                      strokeOpacity={i === selected ? 1 : 0.75}
                      strokeWidth={i === selected ? 2 : 1} vectorEffect="non-scaling-stroke" />
                  ))}
                </svg>
              )}
              {entry && (
                // Reanumbrid HTML-ina: SVG `preserveAspectRatio="none"` venitaks teksti.
                <div className="absolute inset-0 pointer-events-none">
                  {boxes.map((b, i) => b && (
                    <span key={i} data-testid="line-box-label"
                      className={`absolute text-[10px] leading-none px-0.5 rounded -translate-x-full ${
                        i === selected ? 'bg-red-600 text-white' : 'bg-white/80 text-indigo-700'}`}
                      style={{ left: `${b[0] * 100}%`, top: `${b[1] * 100}%` }}>
                      {/* doc_line on juba 1-põhine redaktori rida (= redaktori reanumber) */}
                      {entry.rows[i].doc_line}
                    </span>
                  ))}
                </div>
              )}
              {selBox && (['tl', 'br'] as const).map((c) => (
                <div key={c} data-testid={`handle-${c}`} onPointerDown={startDrag(c)}
                  onClick={(e) => { e.stopPropagation(); justDragged.current = false; }}
                  className={`absolute w-3 h-3 -ml-1.5 -mt-1.5 bg-white border-2 border-red-600 rounded-sm touch-none cursor-nwse-resize`}
                  style={{
                    left: `${(c === 'tl' ? selBox[0] : selBox[2]) * 100}%`,
                    top: `${(c === 'tl' ? selBox[1] : selBox[3]) * 100}%`,
                  }} />
              ))}
              {message && (
                <div className="absolute inset-x-0 top-0 m-2 px-3 py-2 text-sm bg-amber-50 text-amber-800 border border-amber-200 rounded">
                  {message}
                </div>
              )}
            </div>
          )}
        </div>

        <div ref={textPaneRef} className="w-[26rem] shrink-0 overflow-y-auto bg-white border-l border-gray-200 text-sm">
          {entry && entry.rows.map((r, i) => (
            <div key={i} data-row={i} data-testid="line-text-row" onClick={() => setSelected(i)}
              className={`flex gap-2 px-3 py-0.5 cursor-pointer border-l-4 ${
                i === selected ? 'bg-yellow-100 border-red-600'
                : edits[i] ? 'border-green-600 hover:bg-gray-50'
                : 'border-transparent hover:bg-gray-50'}`}>
              <span className="w-7 shrink-0 text-right text-gray-400 tabular-nums">{r.doc_line}</span>
              <span className={`flex-1 font-serif ${r.kind === 'marg' ? 'text-amber-800 italic' : 'text-gray-900'}`}>
                {r.text}
                {!r.box && !edits[i] && (
                  <span className="ml-2 text-xs text-red-600 not-italic">{t('manage.lineBoxes.review.noBox')}</span>
                )}
              </span>
              {edits[i] && (
                <button type="button" title={t('manage.lineBoxes.review.resetRow')}
                  onClick={(e) => { e.stopPropagation(); resetRow(i); }}
                  className="text-gray-400 hover:text-gray-700"><UndoIcon size={14} /></button>
              )}
            </div>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 px-4 py-3 bg-white border-t border-gray-200">
        <button type="button" data-testid="review-bad" disabled={!canBad} onClick={() => void review('bad')}
          className="text-sm text-red-600 hover:text-red-700 disabled:opacity-40">
          {t('manage.lineBoxes.review.bad')} <kbd className="text-xs text-gray-400">2</kbd>
        </button>
        <div className="flex items-center gap-2">
          <button type="button" data-testid="nav-prev" disabled={safeIndex <= 0}
            onClick={() => setIndex(Math.max(safeIndex - 1, 0))}
            className="flex items-center gap-1 px-2 py-1 text-sm text-gray-700 hover:bg-gray-100 rounded disabled:opacity-40">
            <ChevronLeft size={16} />{t('manage.lineBoxes.review.prev')}
          </button>
          <button type="button" data-testid="nav-next" disabled={safeIndex >= list.length - 1}
            onClick={() => setIndex(Math.min(safeIndex + 1, list.length - 1))}
            className="flex items-center gap-1 px-2 py-1 text-sm text-gray-700 hover:bg-gray-100 rounded disabled:opacity-40">
            {t('manage.lineBoxes.review.next')}<ChevronRight size={16} />
          </button>
        </div>
        <div className="flex items-center gap-3">
          {entry && !entry.complete && (
            <span className="text-xs text-amber-700">{t('manage.lineBoxes.review.incomplete')}</span>
          )}
          {edited && (
            <span className="text-xs text-green-700">{t('manage.lineBoxes.review.trial.edited')}</span>
          )}
          <button type="button" data-testid="review-ok" disabled={!canOk} onClick={() => void review('ok')}
            className="px-4 py-1.5 text-sm bg-indigo-600 text-white rounded hover:bg-indigo-700 disabled:opacity-40">
            {t('manage.lineBoxes.review.ok')} <kbd className="text-xs opacity-70">1</kbd>
          </button>
        </div>
      </div>
    </div>
  );
}
