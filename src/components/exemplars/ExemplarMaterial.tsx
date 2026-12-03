/**
 * Eksemplari lehe kaart „pildimaterjal" (spets „Pildimaterjal: üks reegel"):
 * valitud võtme teose lehed (ainult vaatamiseks) ja eksemplari oma pildid samas
 * kaardis. Kaks alapealkirja ainult siis, kui mõlemad osad on olemas.
 * Tühi jaotis on adminile üks rida; avalikule lugejale tühja kaarti ei näidata.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { CompareIcon } from '../icons';
import ExemplarImageEditor from './ExemplarImageEditor';
import AdaImportDialog from './AdaImportDialog';
import PromoteDialog from './PromoteDialog';
import { useNavigate } from 'react-router-dom';
import type { ExemplarManifest } from '../../services/exemplarImagesService';
import type { WorkExemplarsResponse } from '../../services/workApi';
import { withImageToken, type ImageToken } from '../../utils/imageTokenUrl';
import { PAGES_KEY, materialParts, withPageComments, type SeqItem, type Sequence } from './exemplarSequences';
import { NoteDot } from './ItemNoteButton';

interface ExemplarMaterialProps {
  workId: string;
  selected: string;
  data: WorkExemplarsResponse;
  /** Valitud eksemplari manifest (null = laeb / pole). */
  manifest: ExemplarManifest | null;
  canEdit: boolean;
  canCompare: boolean;
  imageToken: ImageToken | null;
  authToken: string | null;
  /** Suur pilt: jada võti (PAGES_KEY | eksemplari id) ja indeks. */
  onOpen: (seqKey: string, index: number) => void;
  onCompare: (seqKey: string, index: number) => void;
  onManifest: (m: ExemplarManifest) => void;
  onImported: () => void;
  /** Tüvi → lehe kommentaarid (#888): kommentaaridega lehel täpp. */
  pageComments?: Record<string, unknown[]>;
}

/** Pikk võrk on vaikimisi piiratud — mitmesaja lehega käsikirjal on ainus eksemplar ühtlasi alus. */
const VISIBLE_LIMIT = 24;
const MIN_COLS = 3;
const MAX_COLS = 8;
const DEFAULT_COLS = 6;

const ExemplarMaterial: React.FC<ExemplarMaterialProps> = ({
  workId, selected, data, manifest, canEdit, canCompare, imageToken, authToken,
  onOpen, onCompare, onManifest, onImported, pageComments,
}) => {
  const { t } = useTranslation(['workspace', 'common']);
  const [cols, setCols] = useState(DEFAULT_COLS);
  const [showAll, setShowAll] = useState<Record<string, boolean>>({});
  const [editing, setEditing] = useState(false);
  const [adaOpen, setAdaOpen] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteExpanded, setPromoteExpanded] = useState(false);
  const navigate = useNavigate();
  // Aluse vahetus (ADR 0089 p 6): ainult piltidega eksemplar, mis ei ole juba alus.
  const isWitness = !!data.exemplars.find(x => x.id === selected)?.text_witness;

  const parts = materialParts(workId, data, selected, manifest?.images ?? null);
  const pages = pageComments ? withPageComments(parts.pages, pageComments) : parts.pages;
  const images = parts.images;
  const isExemplar = selected !== PAGES_KEY;
  const hasPages = pages.items.length > 0;
  const hasImages = (images?.items.length ?? 0) > 0;
  const both = hasPages && hasImages;
  const sign = (url: string) => withImageToken(url, imageToken);

  // Avalikule lugejale tühja kaarti ei ole; adminile on pildita eksemplaril üks rida.
  if (!hasPages && !hasImages && !(canEdit && isExemplar)) return null;

  const grid = (seq: Sequence) => {
    const all = showAll[seq.key] || seq.items.length <= VISIBLE_LIMIT;
    const shown = all ? seq.items : seq.items.slice(0, VISIBLE_LIMIT);
    return (
      <>
        <div className="grid gap-2.5" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
          {shown.map((it, i) => thumb(seq, it, i))}
        </div>
        {!all && (
          <button type="button" onClick={() => setShowAll(s => ({ ...s, [seq.key]: true }))}
            className="mt-2 text-xs text-primary-700 hover:text-primary-900">
            {t('exemplarPage.more', { count: seq.items.length - VISIBLE_LIMIT })} · {t('exemplarPage.showAll')}
          </button>
        )}
      </>
    );
  };

  const thumb = (seq: Sequence, it: SeqItem, i: number) => {
    const pairN = it.pairStem ? data.page_numbers[it.pairStem] : undefined;
    return (
      <button key={it.key} type="button" data-testid="material-thumb" onClick={() => onOpen(seq.key, i)}
        className="group text-left border border-gray-200 rounded-lg overflow-hidden bg-white hover:border-primary-300">
        {/* `object-contain`, MITTE `cover` (nagu halduse PageCard): rõhtne pilt — kaas,
            köide, topeltleht — jääb tervikuna näha; `cover` lõikas küljed 3/4 portreeks. */}
        <span className="relative block">
          <img src={sign(it.thumb)} alt="" loading="lazy" className="block w-full aspect-[3/4] object-contain bg-gray-100" />
          <NoteDot item={it} />
        </span>
        <span className="flex items-center gap-1 px-1.5 py-0.5 text-[11px] text-gray-700 border-t border-gray-100">
          <span className="truncate">{seq.kind === 'pages' ? t('exemplarPage.pageLabel', { n: it.label }) : it.label}</span>
          {pairN !== undefined && (
            <span data-testid="pair-badge" className="ml-auto shrink-0 text-primary-700">
              ⇄ {t('exemplarPage.pageLabel', { n: pairN })}
            </span>
          )}
        </span>
      </button>
    );
  };

  const btn = 'text-xs px-2 py-1 rounded border border-gray-300 bg-white text-gray-700 hover:bg-gray-50';

  return (
    <div className="bg-white rounded-xl border border-gray-200 shadow-sm" data-testid="exemplar-material">
      {(hasPages || hasImages) && (
        <div className="flex flex-wrap items-center gap-2 px-4 sm:px-5 pt-3 text-sm text-gray-600">
          <button type="button" onClick={() => setCols(c => Math.min(c + 1, MAX_COLS))} disabled={cols >= MAX_COLS}
            className="px-2 py-0.5 border rounded disabled:opacity-40" title={t('thumbnails.smaller')}>−</button>
          <input type="range" min={MIN_COLS} max={MAX_COLS} value={MAX_COLS + MIN_COLS - cols}
            onChange={e => setCols(MAX_COLS + MIN_COLS - Number(e.target.value))} aria-label={t('thumbnails.columns')} />
          <button type="button" onClick={() => setCols(c => Math.max(c - 1, MIN_COLS))} disabled={cols <= MIN_COLS}
            className="px-2 py-0.5 border rounded disabled:opacity-40" title={t('thumbnails.larger')}>+</button>
          {canCompare && (
            <button type="button" onClick={() => onCompare(hasImages ? images!.key : pages.key, 0)}
              className={`ml-auto ${btn} inline-flex items-center gap-1`}>
              <CompareIcon size={13} />{t('exemplarPage.compare')}
            </button>
          )}
        </div>
      )}

      {hasPages && (
        <section className="px-4 sm:px-5 py-3">
          <div className="flex flex-wrap items-center gap-2 mb-2">
            {both && <h3 className="text-sm font-semibold text-gray-800">{t('exemplarPage.ownPages')}</h3>}
            <span className="text-xs text-gray-500">{t('exemplarPage.viewOnly')}</span>
            {canEdit && (
              <Link to={`/work/${workId}/manage`} className="ml-auto text-xs text-primary-700 hover:text-primary-900">
                {t('exemplarPage.managePages')}
              </Link>
            )}
          </div>
          {grid(pages)}
        </section>
      )}

      {isExemplar && (hasImages || canEdit) && (
        <section className={`px-4 sm:px-5 py-3 ${hasPages ? 'border-t border-gray-100' : ''}`}>
          <div className="flex flex-wrap items-center gap-2 mb-2">
            {both && <h3 className="text-sm font-semibold text-gray-800">{t('exemplarPage.ownImages')}</h3>}
            {!hasImages && manifest && <span className="text-sm text-gray-500">{t('exemplarPage.noImages')}</span>}
            {canEdit && manifest && (
              <span className="ml-auto flex flex-wrap gap-2">
                <button type="button" className={btn} onClick={() => setEditing(true)}>{t('exemplarImages.editor.upload')}</button>
                <button type="button" className={btn} onClick={() => setAdaOpen(true)}>{t('exemplarPage.adaImport')}</button>
                {hasImages && (
                  <button type="button" className={btn} aria-pressed={editing} onClick={() => setEditing(e => !e)}>
                    {t('exemplarPage.editImages')}
                  </button>
                )}
              </span>
            )}
          </div>
          {hasImages && grid(images!)}
          {/* Aluse vahetus on harv ja suur toiming (uus lehestik, OCR, asendus): kokkupandav plokk
              nagu upload'i ADA import — võimalik, aga mitte esimene valik. Eristub eksemplari rea
              märke parandusest (ADR 0076 §3). */}
          {canEdit && manifest && hasImages && !isWitness && !data.replace_pending && (
            <div data-testid="promote-callout" className="mt-3 border border-gray-200 rounded-lg overflow-hidden">
              <button type="button" onClick={() => setPromoteExpanded(v => !v)} aria-expanded={promoteExpanded}
                className="w-full px-4 py-2 bg-gray-50 flex items-center gap-1.5 text-left hover:bg-gray-100">
                {promoteExpanded
                  ? <ChevronDown size={13} className="text-gray-500 shrink-0" />
                  : <ChevronRight size={13} className="text-gray-500 shrink-0" />}
                <span className="text-xs font-semibold text-gray-700">{t('exemplarPage.promote.open')}</span>
              </button>
              {promoteExpanded && (
                <div className="px-4 py-3 border-t border-gray-200 flex flex-wrap items-center gap-3">
                  <p className="min-w-0 flex-1 text-xs text-gray-700">{t('exemplarPage.promote.callout')}</p>
                  <button type="button" onClick={() => setPromoteOpen(true)}
                    className="shrink-0 px-3 py-1.5 text-sm rounded bg-primary-600 text-white hover:bg-primary-700">
                    {t('exemplarPage.promote.openButton')}
                  </button>
                </div>
              )}
            </div>
          )}
          {editing && canEdit && manifest && (
            <div className="mt-3">
              <ExemplarImageEditor workId={workId} exemplarId={selected} manifest={manifest}
                authToken={authToken} onManifest={onManifest} />
            </div>
          )}
        </section>
      )}

      {promoteOpen && (
        <PromoteDialog workId={workId} exemplarId={selected} exemplars={data.exemplars} authToken={authToken}
          mode="start" onClose={() => setPromoteOpen(false)}
          onStarted={id => navigate(`/upload?resumeUpload=${encodeURIComponent(id)}`)} />
      )}

      {adaOpen && (
        <AdaImportDialog workId={workId} exemplarId={selected} authToken={authToken}
          onPublished={() => { setAdaOpen(false); onImported(); }} onClose={() => setAdaOpen(false)} />
      )}
    </div>
  );
};

export default ExemplarMaterial;
