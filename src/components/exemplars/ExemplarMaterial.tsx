/**
 * Eksemplari lehe kaart „pildimaterjal" (spets „Pildimaterjal: üks reegel"):
 * eksemplari koosseis. Oma piltidega eksemplaril näidatakse AINULT neid; sellest teosesse
 * võetud lehed on üks tekstirida linkidega (muidu oleks sama lehekülg kaks korda). Teose lehed
 * on ruudustikus alusel (tema lehed ONGI eksemplar) ja eksemplaril, millel oma pilte pole.
 * Tühi jaotis on adminile üks rida; avalikule lugejale tühja kaarti ei näidata.
 */
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { CompareIcon } from '../icons';
import AddImagesDialog from './AddImagesDialog';
import ExemplarImageActionBar from './ExemplarImageActionBar';
import AdaImportDialog from './AdaImportDialog';
import PromoteDialog from './PromoteDialog';
import { useNavigate } from 'react-router-dom';
import {
  ManifestConflictError, deleteExemplarImage, fetchExemplarImages, patchExemplarImages, sourceLabel,
  type ExemplarManifest,
} from '../../services/exemplarImagesService';
import { apiErrorMessage } from '../../services/apiClient';
import { useNotify } from '../../contexts/FeedbackContext';
import { computeBlockMoveOrder } from '../../utils/blockReorder';
import {
  applyOrder, buildOrderPatch, changedCount, deleteSequentially, reconcileOrder, toggleSelection, toVisible,
} from './exemplarImageOrder';
import type { WorkExemplarsResponse } from '../../services/workApi';
import { withImageToken, type ImageToken } from '../../utils/imageTokenUrl';
import { PAGES_KEY, imagesSequence, materialParts, withPageComments, type SeqItem, type Sequence } from './exemplarSequences';
import { NoteDot } from './ItemNoteButton';
import ExemplarPaperPanel from './ExemplarPaperPanel';
import { decideMaterialTabs, type MaterialTab } from './materialTabs';
import { formatPageNumbers } from './exemplarCardUtils';
import { WatermarkIcon } from '../icons';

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
  /** Järjekorra mustand lehe valvurile: salvestus „Salvesta ja jätka" jaoks; null = mustandit pole. */
  registerOrderDraft?: (save: (() => Promise<boolean>) | null) => void;
  /** Vaatluste arv sellel eksemplaril (#696, `GET /exemplars` → `observations`). */
  observationCount?: number;
  /** URL-i `?tab` väärtus ja selle muutmine (null = eemalda). */
  tabParam?: string | null;
  onTab?: (tab: MaterialTab | null) => void;
}

/** Pikk võrk on vaikimisi piiratud — mitmesaja lehega käsikirjal on ainus eksemplar ühtlasi alus. */
const VISIBLE_LIMIT = 24;
const MIN_COLS = 3;
const MAX_COLS = 8;
const DEFAULT_COLS = 6;

const ExemplarMaterial: React.FC<ExemplarMaterialProps> = ({
  workId, selected, data, manifest, canEdit, canCompare, imageToken, authToken,
  onOpen, onCompare, onManifest, onImported, pageComments, registerOrderDraft,
  observationCount = 0, tabParam = null, onTab,
}) => {
  const { t } = useTranslation(['workspace', 'common']);
  const [cols, setCols] = useState(DEFAULT_COLS);
  const [showAll, setShowAll] = useState<Record<string, boolean>>({});
  const notify = useNotify();
  // Piltide haldus (#888, 2. osa): valik + järjekorra mustand (ainult ID-d) nagu teose halduses.
  const [addOpen, setAddOpen] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const anchor = useRef<string | null>(null);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [moveTarget, setMoveTarget] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [orderSaving, setOrderSaving] = useState(false);
  const [adaOpen, setAdaOpen] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteExpanded, setPromoteExpanded] = useState(false);
  const navigate = useNavigate();
  // Aluse vahetus (ADR 0089 p 6): ainult piltidega eksemplar, mis ei ole juba alus.
  const witness = data.exemplars.find(x => x.text_witness);
  const isWitness = !!witness && witness.id === selected;

  const savedIds = (manifest?.images ?? []).map(im => im.id);
  const savedKey = savedIds.join(',');
  // Manifest muutus (üleslaadimine, import, kustutus, teise kasutaja muudatus): mustand jätkub
  // uuel alusel, valikust kaovad puuduvad pildid.
  useEffect(() => {
    setDraft(d => (d ? reconcileOrder(d, savedIds) : d));
    setPicked(p => {
      const have = new Set(savedIds);
      const next = new Set([...p].filter(id => have.has(id)));
      return next.size === p.size ? p : next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedKey]);
  const order = draft ?? savedIds;
  const orderDirty = !!draft && changedCount(savedIds, draft) > 0;

  const parts = materialParts(workId, data, selected, manifest?.images ?? null);
  const pages = pageComments ? withPageComments(parts.pages, pageComments) : parts.pages;
  const images = parts.images && manifest && draft
    ? imagesSequence(workId, selected, applyOrder(manifest.images, draft), data.page_numbers)
    : parts.images;
  const isExemplar = selected !== PAGES_KEY;
  const hasImages = (images?.items.length ?? 0) > 0;
  // Manifest võib veel laadida → arv eksemplarivaate eelvaatest.
  const imageCount = images ? images.items.length : (isExemplar ? data.images?.[selected]?.count ?? 0 : 0);
  // Oma piltidega mitte-alus: teose lehti ruudustikus ei korrata.
  const pagesAsText = isExemplar && !isWitness && imageCount > 0 && pages.items.length > 0;
  const hasPages = pages.items.length > 0 && !pagesAsText;
  const both = hasPages && hasImages;
  const sign = (url: string) => withImageToken(url, imageToken);

  const pageNums = formatPageNumbers(pages.items.map(it => Number(it.label)));
  const pagesHint = isWitness
    ? t('exemplarPage.witnessPagesHint', { pages: pageNums })
    : [
      t('exemplarPage.usedPagesHint', { pages: pageNums }),
      witness && t('exemplarPage.witnessIs', { name: [witness.holder, witness.shelfmark].filter(Boolean).join(' ') }),
    ].filter(Boolean).join(' ');
  // Ühine allikas ainult siis, kui KÕIK pildid on samast ADA kirjest.
  const adaRefs = new Set((manifest?.images ?? []).map(im => (im.source.kind === 'ada' ? im.source.ref : undefined)));
  const adaRef = adaRefs.size === 1 ? [...adaRefs][0] : undefined;
  const adaSource = adaRef ? sourceLabel({ kind: 'ada', ref: adaRef }, t) : null;

  const saveOrder = async (): Promise<boolean> => {
    if (!draft || !manifest) return true;
    setOrderSaving(true);
    const conflict = (fresh: ExemplarManifest) => {
      onManifest(fresh);
      setDraft(reconcileOrder(draft, fresh.images.map(im => im.id)));
      notify(t('exemplarImages.manage.orderConflict'), 'warning');
      return false;
    };
    try {
      const fresh = await fetchExemplarImages(workId, selected, authToken);
      const patch = buildOrderPatch(fresh, draft);
      if (!patch) return conflict(fresh);
      // Märget ei saadeta (ilma noteImageId-ta) — server säilitab; muud väljad värskest manifestist.
      const m = await patchExemplarImages(workId, selected, fresh.revision, patch, authToken);
      onManifest(m);
      setDraft(null);
      notify(t(m.git_committed === false ? 'exemplarImages.editor.notCommitted' : 'exemplarImages.manage.orderSaved'),
        m.git_committed === false ? 'warning' : 'success');
      return true;
    } catch (e) {
      if (e instanceof ManifestConflictError) return conflict(e.current);
      notify(apiErrorMessage(e, t('exemplarImages.editor.error')), 'error');
      return false;
    } finally {
      setOrderSaving(false);
    }
  };
  const saveOrderRef = useRef(saveOrder);
  saveOrderRef.current = saveOrder;
  useEffect(() => {
    registerOrderDraft?.(orderDirty ? () => saveOrderRef.current() : null);
  }, [orderDirty, registerOrderDraft]);
  useEffect(() => () => registerOrderDraft?.(null), [registerOrderDraft]);

  const moveResult = picked.size > 0 && moveTarget.trim() !== ''
    ? computeBlockMoveOrder(toVisible(order), picked, moveTarget) : null;
  let moveHintText: string | null = null;
  if (moveResult && !moveResult.ok) {
    if (moveResult.reason === 'anchorInSelection') {
      moveHintText = t('exemplarImages.manage.anchorInSelection', { end: order.length + 1 });
    } else if (moveResult.reason === 'invalidTarget') {
      moveHintText = t('manage.move.invalidTarget');
    }
  }
  // Valik jääb (samad pildid uues kohas), sihtnumber tühjeneb — nagu WorkManage.
  // Salvestuse ajal liigutust ei tehta: PATCH läheks vana mustandiga ja uus liigutus kaoks (ülevaatus M1).
  const doMove = () => {
    if (moveResult?.ok && !orderSaving && !deleting) { setDraft(moveResult.order); setMoveTarget(''); }
  };

  const deleteSelected = async () => {
    if (!manifest || orderDirty) return;
    setDeleting(true);
    const ids = order.filter(id => picked.has(id));
    try {
      const r = await deleteSequentially(ids, manifest.revision,
        (id, rev) => deleteExemplarImage(workId, selected, id, rev, authToken));
      if (r.manifest) onManifest(r.manifest);
      setPicked(p => new Set([...p].filter(id => !r.deleted.includes(id))));
      if (r.failed) {
        notify(t('exemplarImages.manage.deletePartial', {
          done: r.deleted.length, left: ids.length - r.deleted.length,
          error: apiErrorMessage(r.failed.error, t('exemplarImages.editor.error')),
        }), 'error');
        onImported();   // manifest ja andmed serverist uuesti
      } else {
        notify(t('exemplarImages.manage.deleteDone', { count: r.deleted.length }), 'success');
      }
    } finally {
      setDeleting(false);
      setDeleteConfirm(false);
    }
  };

  // Vahekaardid „Pildid | Paber" (#696): arv = ruudustikus näidatav.
  const materialCount = (hasPages ? pages.items.length : 0) + imageCount;
  const tabsDecision = decideMaterialTabs({ tabParam, isExemplar, canEdit, materialCount, observationCount });
  const activeTab = tabsDecision.active;
  useEffect(() => {
    if (tabsDecision.dropParam) onTab?.(null);
  }, [tabsDecision.dropParam, onTab]);

  // Avalikule lugejale tühja kaarti ei ole; adminile on pildita eksemplaril üks rida.
  if (!hasPages && !hasImages && !(canEdit && isExemplar) && observationCount === 0) return null;

  const grid = (seq: Sequence) => {
    // Valikurežiimis kõik pildid: muidu ei saa kaugemaid valida ega sihtnumbrit näha.
    const all = showAll[seq.key] || seq.items.length <= VISIBLE_LIMIT || (selecting && seq.kind === 'images');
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
    const selectable = selecting && seq.kind === 'images';
    const isPicked = selectable && picked.has(it.key);
    const click = (e: React.MouseEvent) => {
      if (selectable) {
        // Ankur loetakse ENNE setState'i: updater jookseb hiljem ja näeks juba uut ankrut.
        const prevAnchor = anchor.current;
        setPicked(p => toggleSelection(p, order, it.key, e.shiftKey, prevAnchor));
        anchor.current = it.key;
        return;
      }
      // Mustandi ajal on ruudustik teises järjekorras — suur pilt avatakse salvestatud indeksiga.
      const idx = seq.kind === 'images' ? savedIds.indexOf(it.key) : i;
      onOpen(seq.key, idx >= 0 ? idx : i);
    };
    return (
      <button key={it.key} type="button" data-testid="material-thumb" data-key={it.key} onClick={click}
        className={`group text-left border rounded-lg overflow-hidden bg-white hover:border-primary-300 ${isPicked
          ? 'border-primary-500 outline outline-2 outline-primary-600' : 'border-gray-200'}`}>
        {/* `object-contain`, MITTE `cover` (nagu halduse PageCard): rõhtne pilt — kaas,
            köide, topeltleht — jääb tervikuna näha; `cover` lõikas küljed 3/4 portreeks. */}
        <span className="relative block">
          <img src={sign(it.thumb)} alt="" loading="lazy" className="block w-full aspect-[3/4] object-contain bg-gray-100" />
          <NoteDot item={it} />
          {selectable && (
            // Positsioon on „Liiguta [nr] pildi järele" number — sildiga pildil muidu ei paista (ülevaatus I1).
            <span data-testid="image-pos"
              className="absolute bottom-1 right-1 px-1 rounded bg-black/60 text-white text-[10px] tabular-nums">{i + 1}</span>
          )}
          {selectable && (
            <span data-testid="image-select" role="checkbox" aria-checked={isPicked}
              className={`absolute top-1 left-1 w-4 h-4 rounded border ${isPicked
                ? 'bg-primary-600 border-primary-600' : 'bg-white/90 border-gray-400'}`} />
          )}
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

  // Kummalgi plokil oma nupp: kõrvutus algab selle ploki esimesest lehest/pildist.
  const compareButton = (seqKey: string) => canCompare && (
    <button type="button" onClick={() => onCompare(seqKey, 0)} className={`${btn} inline-flex items-center gap-1`}>
      <CompareIcon size={13} />{t('exemplarPage.compare')}
    </button>
  );

  return (
    <div className="bg-white rounded-xl border border-gray-200 shadow-sm" data-testid="exemplar-material">
      {tabsDecision.tabs.includes('paper') && (
        <div role="tablist" className="flex gap-4 px-4 sm:px-5 border-b border-gray-200 text-sm">
          {tabsDecision.tabs.map(tab => (
            <button key={tab} type="button" role="tab" aria-selected={activeTab === tab}
              onClick={() => onTab?.(tab)}
              className={`py-2 -mb-px inline-flex items-center gap-1 border-b-2 ${activeTab === tab
                ? 'border-primary-600 font-semibold text-gray-900' : 'border-transparent text-gray-500 hover:text-gray-800'}`}>
              {tab === 'paper' && <WatermarkIcon size={14} />}
              {tab === 'images'
                ? t('exemplarPaper.tabImages', { count: materialCount })
                : t('exemplarPaper.tabPaper', { count: observationCount })}
            </button>
          ))}
        </div>
      )}

      {activeTab === 'paper' && <ExemplarPaperPanel workId={workId} exemplarId={selected} authToken={authToken} />}

      {activeTab === 'images' && (hasPages || hasImages) && (
        <div className="flex flex-wrap items-center gap-2 px-4 sm:px-5 pt-3 text-sm text-gray-600">
          <button type="button" onClick={() => setCols(c => Math.min(c + 1, MAX_COLS))} disabled={cols >= MAX_COLS}
            className="px-2 py-0.5 border rounded disabled:opacity-40" title={t('thumbnails.smaller')}>−</button>
          <input type="range" min={MIN_COLS} max={MAX_COLS} value={MAX_COLS + MIN_COLS - cols}
            onChange={e => setCols(MAX_COLS + MIN_COLS - Number(e.target.value))} aria-label={t('thumbnails.columns')} />
          <button type="button" onClick={() => setCols(c => Math.max(c - 1, MIN_COLS))} disabled={cols <= MIN_COLS}
            className="px-2 py-0.5 border rounded disabled:opacity-40" title={t('thumbnails.larger')}>+</button>
        </div>
      )}

      {activeTab === 'images' && hasPages && (
        <section className="px-4 sm:px-5 py-3" data-testid="pages-section">
          <div className="flex flex-wrap items-center gap-2 mb-2">
            {isExemplar ? (
              <h3 className="text-sm font-semibold text-gray-800">
                {t(isWitness ? 'exemplarPage.witnessPages' : 'exemplarPage.usedPages', { n: pages.items.length })}
              </h3>
            ) : <span className="text-xs text-gray-500">{t('exemplarPage.viewOnly')}</span>}
            <span className="ml-auto flex flex-wrap items-center gap-2">
              {canEdit && (
                <Link to={`/work/${workId}/manage`} className="text-xs text-primary-700 hover:text-primary-900">
                  {t('exemplarPage.managePages')}
                </Link>
              )}
              {compareButton(pages.key)}
            </span>
          </div>
          {isExemplar && <p data-testid="pages-hint" className="mb-3 text-xs text-gray-600">{pagesHint}</p>}
          {grid(pages)}
        </section>
      )}

      {activeTab === 'images' && isExemplar && (hasImages || canEdit) && (
        <section data-testid="images-section" className={`px-4 sm:px-5 py-3 ${hasPages ? 'border-t border-gray-100' : ''}`}>
          <div className="flex flex-wrap items-center gap-2 mb-2">
            {hasImages && (
              <h3 className="text-sm font-semibold text-gray-800">
                {t('exemplarPage.ownImages', { n: images!.items.length })}
              </h3>
            )}
            {!hasImages && manifest && <span className="text-sm text-gray-500">{t(hasPages ? 'exemplarPage.noExtraImages' : 'exemplarPage.noImages')}</span>}
            <span className="ml-auto flex flex-wrap items-center gap-2">
              {canEdit && manifest && (
                <>
                <button type="button" className={btn} onClick={() => setAddOpen(true)}>{t('exemplarImages.editor.upload')}</button>
                <button type="button" className={btn} onClick={() => setAdaOpen(true)}>{t('exemplarPage.adaImport')}</button>
                {hasImages && (
                  <button type="button" className={btn} aria-pressed={selecting}
                    onClick={() => { setSelecting(v => !v); setPicked(new Set()); anchor.current = null; setDeleteConfirm(false); }}>
                    {selecting ? t('exemplarImages.manage.selectDone') : t('exemplarImages.manage.select')}
                  </button>
                )}
                </>
              )}
              {hasImages && compareButton(images!.key)}
            </span>
          </div>
          {hasImages && (
            <p data-testid="images-hint" className="mb-3 text-xs text-gray-600">
              {t('exemplarPage.ownImagesHint')}
              {both && <> {t('exemplarPage.ownImagesOverlap')}</>}
              {adaSource && (
                <> {t('exemplars.source')}:{' '}
                  <a href={adaSource.href} target="_blank" rel="noopener noreferrer"
                    className="text-primary-700 hover:text-primary-900">{adaSource.text}</a>
                </>
              )}
            </p>
          )}
          {hasImages && pagesAsText && (
            <p data-testid="used-pages" className="mb-3 text-xs text-gray-600">
              {t('exemplarPage.usedInWork', { count: pages.items.length })}{' '}
              {pageNums.split(', ').map((range, i) => (
                <React.Fragment key={range}>
                  {i > 0 && ', '}
                  <Link to={`/work/${workId}/${parseInt(range, 10)}`} className="text-primary-700 hover:text-primary-900">{range}</Link>
                </React.Fragment>
              ))}
            </p>
          )}
          {hasImages && <div data-testid="exemplar-images">{grid(images!)}</div>}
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
        </section>
      )}

      {promoteOpen && (
        <PromoteDialog workId={workId} exemplarId={selected} exemplars={data.exemplars} authToken={authToken}
          mode="start" onClose={() => setPromoteOpen(false)}
          onStarted={id => navigate(`/upload?resumeUpload=${encodeURIComponent(id)}`)} />
      )}

      {canEdit && isExemplar && activeTab === 'images' && (
        <ExemplarImageActionBar
          selectedCount={selecting ? picked.size : 0}
          onClearSelection={() => { setPicked(new Set()); anchor.current = null; setDeleteConfirm(false); }}
          moveTarget={moveTarget} setMoveTarget={setMoveTarget}
          moveCanApply={!!moveResult?.ok && !orderSaving && !deleting} moveHintText={moveHintText} onMove={doMove}
          orderDirty={orderDirty} changedCount={draft ? changedCount(savedIds, draft) : 0}
          orderSaving={orderSaving} onOrderSave={() => void saveOrder()} onOrderDiscard={() => setDraft(null)}
          deleteConfirm={deleteConfirm} deleting={deleting}
          onDeleteClick={() => setDeleteConfirm(true)} onDeleteGo={() => void deleteSelected()}
          onDeleteCancel={() => setDeleteConfirm(false)} />
      )}

      {addOpen && (
        <AddImagesDialog workId={workId} exemplarId={selected} authToken={authToken}
          onUploaded={m => { setAddOpen(false); onManifest(m); }} onClose={() => setAddOpen(false)} />
      )}

      {adaOpen && (
        <AdaImportDialog workId={workId} exemplarId={selected} authToken={authToken}
          onPublished={() => { setAdaOpen(false); onImported(); }} onClose={() => setAdaOpen(false)} />
      )}
    </div>
  );
};

export default ExemplarMaterial;
