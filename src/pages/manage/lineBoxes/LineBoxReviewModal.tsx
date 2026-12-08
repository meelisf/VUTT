import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { useUser } from '../../../contexts/UserContext';
import { useNotify } from '../../../contexts/FeedbackContext';
import { ApiError } from '../../../services/apiClient';
import {
  getPageLineBoxes, reviewLineBoxes, type LineBoxEntry, type LineBoxPageState,
} from '../../../services/lineBoxApi';
import { sha256OfUrl } from '../../../components/lineFollow/imageHash';

/**
 * Reakastide ülevaatus (#897, spekk §4): pilt + kastid SVG-s, Sobib / Vigane.
 * Kastid joonistatakse ainult siis, kui KUVATUD pildi räsi klapib kirje räsiga
 * (sama URL-i baitidest, mida `<img>` näitab) — muidu „pilt on muutunud".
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
        else setView({ kind: 'ready', entry: res });
      } catch {
        if (!cancelled) setView({ kind: 'error' });
      }
    })();
    return () => { cancelled = true; };
    // imageUrlOf on kutsuja inline-funktsioon; võti on fail + uuestilaadimine.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workId, file, authToken, reloadNonce]);

  const entry = view.kind === 'ready' ? view.entry : null;
  const canOk = !!entry && entry.complete && !busy;
  const canBad = !!entry && !busy;

  const review = useCallback(async (state: 'ok' | 'bad') => {
    if (!entry || !file || !authToken || busy) return;
    if (state === 'ok' && !entry.complete) return;
    setBusy(true);
    try {
      await reviewLineBoxes(workId, authToken, { file, entry_id: entry.entry_id, state });
      setLocal((m) => ({ ...m, [file]: state }));
      onReviewed(file, state);
      // Filtris langeb leht loendist välja ja indeks osutab juba järgmisele.
      if (!onlyPending || !states) setIndex((i) => Math.min(i + 1, files.length - 1));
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
  }, [entry, file, authToken, busy, workId, onReviewed, onlyPending, states, files.length, notify, t]);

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
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [review, onClose, safeIndex, list.length]);

  const message = view.kind === 'changed' ? t('manage.lineBoxes.review.changed')
    : view.kind === 'none' ? t('manage.lineBoxes.review.none')
    : view.kind === 'error' ? t('manage.lineBoxes.review.loadError')
    : view.kind === 'loading' ? t('manage.lineBoxes.review.loading') : null;

  return (
    <div className="fixed inset-0 z-[1300] bg-black/70 flex flex-col" role="dialog" aria-modal="true">
      <div className="flex items-center justify-between gap-3 px-4 py-2 bg-white border-b border-gray-200">
        <div className="text-sm text-gray-700">
          {t('manage.lineBoxes.review.title')}
          {file && <span className="ml-2 text-gray-500">{file} ({safeIndex + 1} / {list.length})</span>}
        </div>
        <div className="flex items-center gap-4">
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

      <div className="flex-1 min-h-0 flex items-center justify-center p-4">
        {!file ? (
          <div className="text-white text-sm">{t('manage.lineBoxes.review.empty')}</div>
        ) : (
          <div className="relative max-h-full max-w-full inline-block">
            <img src={imageUrlOf(file)} alt={file} className="block max-h-[calc(100vh-9rem)] max-w-full" />
            {entry && (
              <svg viewBox="0 0 1 1" preserveAspectRatio="none"
                className="absolute inset-0 w-full h-full pointer-events-none">
                {entry.rows.map((r, i) => r.box && (
                  <g key={i}>
                    <rect data-testid="line-box-rect" x={r.box[0]} y={r.box[1]}
                      width={r.box[2] - r.box[0]} height={r.box[3] - r.box[1]}
                      fill="rgba(79,70,229,0.12)" stroke={r.kind === 'marg' ? '#d97706' : '#4f46e5'}
                      strokeWidth={0.002} vectorEffect="non-scaling-stroke" />
                  </g>
                ))}
              </svg>
            )}
            {entry && (
              // Reanumbrid HTML-ina: SVG `preserveAspectRatio="none"` venitaks teksti.
              <div className="absolute inset-0 pointer-events-none">
                {entry.rows.map((r, i) => r.box && (
                  <span key={i} data-testid="line-box-label" className="absolute text-[10px] leading-none bg-indigo-600 text-white px-0.5 rounded"
                    style={{ left: `${r.box[0] * 100}%`, top: `${r.box[1] * 100}%` }}>
                    {/* doc_line on juba 1-põhine redaktori rida (= redaktori reanumber) */}
                    {r.doc_line}
                  </span>
                ))}
              </div>
            )}
            {message && (
              <div className="absolute inset-x-0 top-0 m-2 px-3 py-2 text-sm bg-amber-50 text-amber-800 border border-amber-200 rounded">
                {message}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between gap-3 px-4 py-3 bg-white border-t border-gray-200">
        <button type="button" data-testid="review-bad" disabled={!canBad} onClick={() => void review('bad')}
          className="text-sm text-red-600 hover:text-red-700 disabled:opacity-40">
          {t('manage.lineBoxes.review.bad')} <kbd className="text-xs text-gray-400">2</kbd>
        </button>
        <div className="flex items-center gap-3">
          {entry && !entry.complete && (
            <span className="text-xs text-amber-700">{t('manage.lineBoxes.review.incomplete')}</span>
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
