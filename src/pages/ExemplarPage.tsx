import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Copy, Loader2 } from 'lucide-react';
import Header from '../components/Header';
import UnsavedChangesDialog from '../components/UnsavedChangesDialog';
import ExemplarList, { type ExemplarListHandle } from '../components/exemplars/ExemplarList';
import ExemplarMaterial from '../components/exemplars/ExemplarMaterial';
import ExemplarImageModal from '../components/exemplars/ExemplarImageModal';
import ExemplarCompareModal, { type CompareSide } from '../components/exemplars/ExemplarCompareModal';
import {
  PAGES_KEY, defaultSelection, imagesSequence, materialParts, pagesSequence, withPageComments, type Sequence,
} from '../components/exemplars/exemplarSequences';
import type { NoteProps, SaveResult } from '../components/exemplars/ItemNoteButton';
import { runImageMetaSave, type ImageMetaFields } from '../components/exemplars/imageNoteDraft';
import { orderExemplars } from '../components/exemplars/exemplarCardUtils';
import { useNotify } from '../contexts/FeedbackContext';
import { useUser } from '../contexts/UserContext';
import { useImageToken, withImageToken } from '../contexts/ImageTokenContext';
import { useMeiliIndex } from '../contexts/MeilisearchContext';
import { useUnsavedChangesGuard } from '../hooks/useUnsavedChangesGuard';
import { getWorkExemplars, type WorkExemplarsResponse } from '../services/workApi';
import { finishReplace } from '../services/promoteApi';
import {
  ManifestConflictError, fetchExemplarImages, fetchExemplarNotes, patchExemplarImages, sourceLabel,
  type ExemplarManifest, type ExemplarNotes,
} from '../services/exemplarImagesService';
import { apiErrorMessage, apiGet } from '../services/apiClient';
import { getWorkMetadata } from '../services/workService';
import { FILE_API_URL } from '../config';
import { canEditWork, isAtLeast } from '../utils/roleUtils';
import { isManuscriptType } from '../utils/metadataUtils';

type Archives = Record<string, { name: string; url?: string }>;
const EMPTY_MANIFEST: ExemplarManifest = { revision: 0, images: [], imports: {} };
const EMPTY_NOTES: ExemplarNotes = { image_notes: {}, page_comments: {} };

/** Kõrvutuse pool URL-is: jada + üksuse viide (pildi id | lehe tüvi | vana indeks). */
export interface CompareRef { seq: string; ref: string }

/** `?cmp=<vasak jada>:<viide>~<parem jada>:<viide>`; vigane → null (kõrvutust ei avata).
 *  Viide on üksuse VÕTI (pildi id, lehe tüvi), et link jääks kehtima ka siis, kui
 *  pilte ümber järjestatakse või teosele lehti lisatakse — lingid lähevad kommentaaridesse. */
export function parseCompareParam(raw: string | null): [CompareRef, CompareRef] | null {
  if (!raw) return null;
  const sides = raw.split('~');
  if (sides.length !== 2) return null;
  const out: CompareRef[] = [];
  for (const part of sides) {
    const m = /^([A-Za-z0-9_-]+):([^~:]+)$/.exec(part);
    if (!m) return null;
    out.push({ seq: m[1], ref: m[2] });
  }
  return [out[0], out[1]];
}

/** Viide → indeks jadas: esmalt üksuse võti; kui sellist pole ja viide on number, siis
 *  vana kuju (`:<indeks>`, enne 2026-11-11 tehtud lingid). Lahendamatu → null. */
export function resolveCompareRef(r: CompareRef, seqs: Sequence[]): CompareSide | null {
  const seq = seqs.find(q => q.key === r.seq);
  if (!seq) return null;
  const i = seq.items.findIndex(it => it.key === r.ref);
  if (i >= 0) return { seq: r.seq, index: i };
  if (/^\d+$/.test(r.ref) && Number(r.ref) < seq.items.length) return { seq: r.seq, index: Number(r.ref) };
  return null;
}

/** Indeks → viide (üksuse võti); tühja jada korral indeks ise. */
export function compareRefOf(side: CompareSide, seqs: Sequence[]): CompareRef {
  const key = seqs.find(q => q.key === side.seq)?.items[side.index]?.key;
  return { seq: side.seq, ref: key ?? String(side.index) };
}

const compareParam = (l: CompareRef, r: CompareRef) => `${l.seq}:${l.ref}~${r.seq}:${r.ref}`;

/**
 * Eksemplari leht (spets 2026-11-10, ADR 0076/0079): `/work/:workId/exemplar/:exemplarId?`.
 *
 * `:exemplarId` = eksemplari id või `pages` (rida „Teose lehed", alus märkimata);
 * puudub → vaikimisi valik (`defaultSelection`), mis kirjutatakse URL-i `replace`-iga.
 * `?image=<võti>` = suur pilt avatud; `?cmp=…` = kõrvutus (võtmed, vt `parseCompareParam`);
 * `?page=N` = töölaual avatud leht (tagasilink, püsilinki ei lähe).
 *
 * Leheloend tuleb `GET /works/{id}/exemplars` vastusest (kettalt), MITTE Meilist.
 * Kirje toimetamine käib `ExemplarList`-is; töövaade eksemplari pilte ei näe.
 */
const ExemplarPage: React.FC = () => {
  const { t } = useTranslation(['workspace', 'common']);
  const { workId = '', exemplarId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { user, authToken } = useUser();
  const index = useMeiliIndex();
  // Pikk vaade: allkiri uueneb enne aegumist (nagu teose haldus).
  const imageToken = useImageToken(workId, { refresh: true });
  const canEdit = isAtLeast(user?.role, 'admin') && !!authToken;

  const [data, setData] = useState<WorkExemplarsResponse | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [title, setTitle] = useState('');
  const [isManuscript, setIsManuscript] = useState(false);
  // Teose ulatus (kogud) töölaua lingi õiguse jaoks (`canEditWork`, sama mis töölaua readOnly).
  const [workScope, setWorkScope] = useState<{ collections?: string[] } | null>(null);
  // Märkmed (#888): paaris piltide märkmed + lehe kommentaarid (kettalt, serverist).
  const [notes, setNotes] = useState<ExemplarNotes>(EMPTY_NOTES);
  // Märke mustandid instantsi kaupa (kõrvutuses kaks poolt korraga): võti → salvestus.
  const noteDrafts = useRef(new Map<string, () => Promise<boolean>>());
  const [noteDraftCount, setNoteDraftCount] = useState(0);
  const registerDraft = useCallback((key: string, save: (() => Promise<boolean>) | null) => {
    const m = noteDrafts.current;
    if (save) m.set(key, save); else m.delete(key);
    setNoteDraftCount(m.size);
  }, []);
  const noteDirty = noteDraftCount > 0;
  // Piltide järjekorra mustand (#888, 2. osa): `ExemplarMaterial` registreerib salvestuse.
  const orderSaveRef = useRef<(() => Promise<boolean>) | null>(null);
  const [orderDirty, setOrderDirty] = useState(false);
  const registerOrderDraft = useCallback((save: (() => Promise<boolean>) | null) => {
    orderSaveRef.current = save;
    setOrderDirty(!!save);
  }, []);
  const [archives, setArchives] = useState<Archives>({});
  // Manifest koos eksemplari id-ga: teise eksemplari vana manifest ei tohi vilksatada.
  const [manifestState, setManifestState] = useState<{ eid: string; m: ExemplarManifest } | null>(null);
  // Kõrvutuse jadade jaoks: kõigi piltidega eksemplaride manifestid (laetakse avamisel).
  const [otherManifests, setOtherManifests] = useState<Record<string, ExemplarManifest>>({});
  const [listDirty, setListDirty] = useState(false);
  const notify = useNotify();
  const listRef = useRef<ExemplarListHandle>(null);

  // ÜKS valvur (ruuter lubab ühe blockeri): eksemplari kirje mustand JA märke mustandid.
  // „Salvesta ja jätka" salvestab kõik. Pildi/kõrvutuse vahetus käib `?image=`/`?cmp=` kaudu
  // sama tee all — blocker seda ei püüa; seda valvatakse AINULT märke mustandi korral (#888),
  // kirje mustand jääb pildi vaatamise ajal puutumata.
  const { dialogProps, runGuarded } = useUnsavedChangesGuard({
    isDirty: listDirty || noteDirty || orderDirty,
    onSave: async () => {
      for (const save of [...noteDrafts.current.values()]) if (!(await save())) return false;
      if (orderSaveRef.current && !(await orderSaveRef.current())) return false;
      return listDirty ? (listRef.current?.saveDraft() ?? Promise.resolve(true)) : true;
    },
  });
  const guardNote = (fn: () => void) => (noteDirty ? runGuarded(fn) : fn());

  const pageParam = searchParams.get('page');
  const backPage = pageParam && /^\d+$/.test(pageParam) ? Number(pageParam) : null;
  const pageQuery = backPage ? `?page=${backPage}` : '';

  // Päringute järjekorranumbrid (N19-11): kirjutab ainult viimane päring — teose või
  // eksemplari kiirel vahetusel ei tohi hilinenud vana vastus uut üle kirjutada.
  const dataSeq = useRef(0);
  const manifestSeq = useRef(0);

  const loadData = useCallback(async () => {
    const seq = ++dataSeq.current;
    try {
      const next = await getWorkExemplars(workId, authToken);
      if (seq !== dataSeq.current) return;
      setData(next);
      setLoadError(false);
    } catch {
      if (seq === dataSeq.current) setLoadError(true);
    }
  }, [workId, authToken]);

  // Pooleli lehestiku asenduse lõpetamine märgi järgi (ADR 0089 p 6). Tulemus eristatakse:
  // `restored` = vana lehestik taastati, vahetust EI toimunud.
  const [finishing, setFinishing] = useState(false);
  const finishPending = useCallback(async () => {
    const pending = data?.replace_pending;
    if (!pending) return;
    setFinishing(true);
    try {
      const r = await finishReplace(workId, pending.upload_id, authToken);
      notify(t(`exemplarPage.replacePending.result.${r}`), r === 'replaced' ? 'success' : 'warning');
    } catch (e) {
      notify(apiErrorMessage(e, t('exemplarPage.promote.failed')), 'error');
    } finally {
      setFinishing(false);
      void loadData();
    }
  }, [data, workId, authToken, notify, t, loadData]);

  useEffect(() => { void loadData(); }, [loadData]);

  // Lehe kommentaarid (kõrvutuse ja vaaturi teose lehtede pool). Tõrge = märkmeteta vaade.
  useEffect(() => {
    if (!workId) return;
    let cancelled = false;
    fetchExemplarNotes(workId, authToken)
      .then(n => { if (!cancelled) setNotes({ image_notes: n?.image_notes ?? {}, page_comments: n?.page_comments ?? {} }); })
      .catch(() => { if (!cancelled) setNotes(EMPTY_NOTES); });
    return () => { cancelled = true; };
  }, [workId, authToken]);

  useEffect(() => {
    if (!index || !workId) return;
    let cancelled = false;
    getWorkMetadata(index, workId).then(w => {
      if (cancelled || !w) return;
      setTitle(w.title || '');
      setIsManuscript(isManuscriptType(w.type));
      setWorkScope({ collections: (w as { collections?: string[] }).collections });
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [index, workId]);

  useEffect(() => {
    apiGet<{ archives?: Archives }>(`${FILE_API_URL}/config/archives`)
      .then(d => { if (d?.archives) setArchives(d.archives); })
      .catch(() => {});
  }, []);

  // Id-ta aadress → vaikimisi valik URL-i (jagatav link näitab sama).
  const fallback = data ? defaultSelection(data) : null;
  useEffect(() => {
    if (!exemplarId && fallback) {
      navigate(`/work/${workId}/exemplar/${fallback}${pageQuery}`, { replace: true });
    }
  }, [exemplarId, fallback, workId, pageQuery, navigate]);

  const selected = exemplarId ?? fallback;
  const selectedExemplar = data?.exemplars.find(x => x.id === selected) ?? null;
  const imageCount = selectedExemplar ? data?.images?.[selectedExemplar.id]?.count ?? 0 : 0;

  const loadManifest = useCallback(async (eid: string) => {
    const seq = ++manifestSeq.current;
    let m: ExemplarManifest;
    try {
      m = await fetchExemplarImages(workId, eid, authToken);
    } catch {
      m = EMPTY_MANIFEST;
    }
    if (seq === manifestSeq.current) setManifestState({ eid, m });
  }, [workId, authToken]);

  useEffect(() => {
    const eid = selectedExemplar?.id;
    if (!eid) return;
    // Pildita eksemplari manifesti vajab ainult toimetaja (üleslaadimine).
    if (imageCount > 0 || canEdit) void loadManifest(eid);
    else { manifestSeq.current++; setManifestState({ eid, m: EMPTY_MANIFEST }); }
  }, [selectedExemplar?.id, imageCount, canEdit, loadManifest]);

  const manifest = manifestState && manifestState.eid === selectedExemplar?.id ? manifestState.m : null;
  const manifestOf = (eid: string): ExemplarManifest | undefined =>
    (manifestState?.eid === eid ? manifestState.m : undefined) ?? otherManifests[eid];

  // ── Kõrvutus ──────────────────────────────────────────────────────────────
  const cmp = parseCompareParam(searchParams.get('cmp'));
  const withImages = data ? orderExemplars(data.exemplars).filter(x => (data.images?.[x.id]?.count ?? 0) > 0) : [];
  const canCompare = !!data && ((data.page_files?.length ?? 0) > 0 ? 1 : 0) + withImages.length >= 2;
  const missingManifests = withImages.filter(x => !manifestOf(x.id)).map(x => x.id);
  const missingKey = missingManifests.join(',');
  useEffect(() => {
    if (!cmp || !missingKey) return;
    let cancelled = false;
    for (const eid of missingKey.split(',')) {
      fetchExemplarImages(workId, eid, authToken)
        .then(m => { if (!cancelled) setOtherManifests(prev => ({ ...prev, [eid]: m })); })
        .catch(() => { if (!cancelled) setOtherManifests(prev => ({ ...prev, [eid]: EMPTY_MANIFEST })); });
    }
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!!cmp, missingKey, workId, authToken]);

  const compareSeqs: Sequence[] | null = data && cmp && missingManifests.length === 0 ? [
    withPageComments(pagesSequence(workId, data), notes.page_comments),
    ...orderExemplars(data.exemplars).map(x =>
      imagesSequence(workId, x.id, manifestOf(x.id)?.images ?? [], data.page_numbers)),
  ] : null;
  const cmpSides: [CompareSide, CompareSide] | null = compareSeqs && cmp
    ? (() => {
      const l = resolveCompareRef(cmp[0], compareSeqs);
      const r = resolveCompareRef(cmp[1], compareSeqs);
      return l && r ? [l, r] : null;
    })()
    : null;

  /** Kõrvutuse avamine: vasak = kust vajutati; parem = paari leht → ?page → algus.
   *  Kirjutab võtmed (pildi id / lehe tüvi); teise eksemplari manifest ei pruugi veel
   *  laetud olla — siis „0" (vana indeksikuju lahendub esimeseks pildiks). */
  const openCompare = (seqKey: string, item: { key: string; stem?: string; pairStem?: string } | undefined) => {
    if (!data || !item) return;
    const all = pagesSequence(workId, data);
    const left: CompareRef = seqKey === PAGES_KEY
      ? { seq: PAGES_KEY, ref: item.stem ?? item.key }
      : { seq: seqKey, ref: item.key };
    let right: CompareRef;
    if (left.seq !== PAGES_KEY && all.items.length > 0) {
      const paired = item.pairStem && all.items.some(it => it.stem === item.pairStem) ? item.pairStem : undefined;
      const fromBack = backPage ? all.items[Math.min(backPage - 1, all.items.length - 1)].key : undefined;
      right = { seq: PAGES_KEY, ref: paired ?? fromBack ?? all.items[0].key };
    } else {
      const other = withImages.find(x => x.id !== left.seq);
      const otherImages = other ? manifestOf(other.id)?.images : undefined;
      // Lehega paaris pilt, kui see on teada; muidu eksemplari esimene pilt.
      const pairedImage = otherImages?.find(im => im.page && im.page === item.stem);
      right = other ? { seq: other.id, ref: (pairedImage ?? otherImages?.[0])?.id ?? '0' }
        : { seq: PAGES_KEY, ref: all.items[0]?.key ?? '0' };
    }
    const next = new URLSearchParams(searchParams);
    next.delete('image');
    next.set('cmp', compareParam(left, right));
    guardNote(() => setSearchParams(next, { replace: true }));
  };

  const setCompare = (l: CompareSide, r: CompareSide) => {
    if (!compareSeqs) return;
    const next = new URLSearchParams(searchParams);
    next.set('cmp', compareParam(compareRefOf(l, compareSeqs), compareRefOf(r, compareSeqs)));
    guardNote(() => setSearchParams(next, { replace: true }));
  };

  /** Jagatav link: ainult tee + vaate parameeter (`image` või `cmp`). `?page=` on
   *  töölaua tagasilingi kontekst ega kuulu püsilinki. */
  const shareUrl = (param: 'image' | 'cmp', value: string) => {
    const q = new URLSearchParams({ [param]: value });
    return `${window.location.origin}/work/${workId}/exemplar/${selected}?${q.toString()}`;
  };
  const closeCompare = () => {
    const next = new URLSearchParams(searchParams);
    next.delete('cmp');
    guardNote(() => setSearchParams(next, { replace: true }));
  };

  const storeManifest = (eid: string, m: ExemplarManifest) => {
    setOtherManifests(prev => ({ ...prev, [eid]: m }));
    if (manifestState?.eid === eid) setManifestState({ eid, m });
  };

  /** Paari salvestus: pildi `page` uueks tüveks. 409 (revisjon või kadunud leht) →
   *  teade, manifest veast ja leheloend serverist uuesti. */
  const savePair = async (eid: string, imageKey: string, stem: string) => {
    const m = manifestOf(eid);
    if (!m) return;
    const images = m.images.map(im => (im.id === imageKey ? { ...im, page: stem } : im));
    try {
      const out = await patchExemplarImages(workId, eid, m.revision, images, authToken);
      storeManifest(eid, out);
      notify(t(out.git_committed === false ? 'exemplarImages.editor.notCommitted' : 'compare.pairSaved'),
        out.git_committed === false ? 'warning' : 'success');
    } catch (e) {
      if (e instanceof ManifestConflictError) {
        notify(t('exemplarImages.editor.conflict'), 'warning');
        storeManifest(eid, e.current);
        void loadData();
      } else {
        notify(apiErrorMessage(e, t('exemplarImages.editor.error')), 'error');
      }
    }
  };

  /** Pildi märke/sildi salvestus (#888): värske manifest, väljapõhine võrdlus, märge ainult
   *  sellel pildil. Konflikt → võrdlus hüpikaknas; kirjutust ei toimu. */
  const saveImageMeta = async (eid: string, imageId: string, base: ImageMetaFields,
    draft: ImageMetaFields): Promise<SaveResult> => {
    try {
      const r = await runImageMetaSave({
        fetchFresh: () => fetchExemplarImages(workId, eid, authToken),
        patch: (rev, images) => patchExemplarImages(workId, eid, rev, images, authToken, { noteImageId: imageId }),
        imageId, base, draft,
      });
      if (r.kind === 'noop') return { ok: true };
      storeManifest(eid, r.manifest);
      if (r.kind === 'conflict') return { ok: false, fresh: r.fresh };
      if (r.kind === 'gone') { notify(t('exemplarNote.gone'), 'warning'); return { ok: true }; }
      notify(t(r.manifest.git_committed === false ? 'exemplarImages.editor.notCommitted' : 'exemplarNote.saved'),
        r.manifest.git_committed === false ? 'warning' : 'success');
      // Töölaua sild ja pisipiltide täpid loevad serverit → värskenda.
      fetchExemplarNotes(workId, authToken).then(n => setNotes(n)).catch(() => {});
      return { ok: true };
    } catch (e) {
      notify(apiErrorMessage(e, t('exemplarImages.editor.error')), 'error');
      return { ok: false, error: true };
    }
  };

  const imageNotes: Record<string, { note?: string; label?: string }> = {};
  for (const m of [...Object.values(otherManifests), ...(manifestState ? [manifestState.m] : [])]) {
    for (const im of m.images) imageNotes[im.id] = { note: im.note, label: im.label };
  }
  const noteProps: NoteProps = {
    canEdit,
    imageNotes,
    pageComments: notes.page_comments,
    workspaceHref: data && canEditWork(user, workScope)
      ? stem => `/work/${workId}/${data.page_numbers[stem] ?? 1}?notes=add` : undefined,
    onSave: saveImageMeta,
    registerDraft,
    guard: guardNote,
  };

  const seqLabel = (key: string) => {
    if (!data) return { main: key };
    if (key === PAGES_KEY) {
      const w = data.exemplars.find(x => x.text_witness);
      return {
        main: t('compare.pagesSeq'),
        sub: w ? t('compare.witnessIs', { name: [w.holder, w.shelfmark].filter(Boolean).join(' ') }) : t('compare.witnessUnset'),
      };
    }
    const x = data.exemplars.find(e => e.id === key);
    const n = data.images?.[key]?.count ?? 0;
    return {
      main: x ? [x.holder, x.shelfmark].filter(Boolean).join(' ') : key,
      sub: n ? t('exemplarImages.count', { count: n }) : t('compare.noMaterial'),
    };
  };


  /** Vahekaart URL-is (#696); vahekaardi vahetus mustandeid ei kaota → valvurita. */
  const setTab = useCallback((tab: 'images' | 'paper' | null) => {
    setSearchParams(prev => {
      const next = new URLSearchParams(prev);
      if (tab) next.set('tab', tab); else next.delete('tab');
      return next;
    }, { replace: true });
  }, [setSearchParams]);

  const select = (key: string) => navigate(`/work/${workId}/exemplar/${key}${pageQuery}`);

  // Suur pilt: võti otsitakse valitud võtme jadadest (oma pildid, siis teose lehed).
  const parts = data && selected && (selected === PAGES_KEY || selectedExemplar)
    ? materialParts(workId, data, selected, manifest?.images ?? null) : null;
  const seqs: Sequence[] = parts
    ? [parts.images, withPageComments(parts.pages, notes.page_comments)].filter((s): s is Sequence => !!s) : [];
  const imageKey = searchParams.get('image');
  const open = (() => {
    if (!imageKey) return null;
    for (const seq of seqs) {
      const i = seq.items.findIndex(it => it.key === imageKey);
      if (i >= 0) return { seq, index: i };
    }
    return null;
  })();

  const setImage = (key: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (key) next.set('image', key); else next.delete('image');
    guardNote(() => setSearchParams(next, { replace: true }));
  };
  const openItem = (seqKey: string, i: number) => {
    const seq = seqs.find(s => s.key === seqKey);
    const it = seq?.items[i];
    if (it) setImage(it.key);
  };

  const openImage = open && open.seq.kind === 'images'
    ? manifest?.images.find(im => im.id === open.seq.items[open.index].key) : undefined;
  const sourceLine = openImage
    ? (() => {
      const s = sourceLabel(openImage.source, t);
      return { text: [s.text, openImage.source.license].filter(Boolean).join(' · '), href: s.href };
    })()
    : undefined;

  const modalTitle = selectedExemplar
    ? [selectedExemplar.holder, selectedExemplar.shelfmark].filter(Boolean).join(' ')
    : t('exemplarPage.pagesRow');

  const notFound = !!data && !!selected && selected !== PAGES_KEY && !selectedExemplar;

  return (
    <div className="min-h-screen bg-gray-50">
      <Header />
      <div className="max-w-4xl mx-auto px-4 py-8">
        <div className="flex items-center gap-3 mb-6">
          <Link to={backPage ? `/work/${workId}/${backPage}` : `/work/${workId}`}
            className="flex items-center gap-1.5 text-sm text-gray-600 hover:text-gray-900 transition-colors">
            <ArrowLeft size={16} />
            {backPage ? t('exemplarPage.backToPage', { n: backPage }) : t('exemplarImages.back')}
          </Link>
        </div>

        <div className="flex items-center gap-3 mb-6">
          <div className="p-2 bg-sky-100 rounded-lg">
            <Copy size={20} className="text-sky-700" />
          </div>
          <div className="min-w-0">
            <h1 className="text-xl font-bold text-gray-900">{t('exemplarPage.title')}</h1>
            {title && <p className="text-sm text-gray-500 mt-0.5">{title}</p>}
          </div>
        </div>

        {loadError && <p className="mb-4 text-sm text-red-700">{t('exemplars.loadError')}</p>}
        {!loadError && !data && (
          <div className="mt-10 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-primary-600" /></div>
        )}

        {data && (
          <div className="space-y-6">
            {canEdit && data.replace_pending && (
              <div className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                <span>{t('exemplarPage.replacePending.text')}</span>
                <button type="button" onClick={finishPending} disabled={finishing}
                  className="ml-auto px-3 py-1.5 rounded bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
                  {t('exemplarPage.replacePending.finish')}
                </button>
              </div>
            )}
            <ExemplarList ref={listRef} workId={workId} authToken={authToken} userRole={user?.role}
              isManuscript={isManuscript} data={data} archives={archives}
              onArchiveAdded={(id, info) => setArchives(prev => ({ ...prev, [id]: info }))}
              selected={selected} onSelect={select} onChanged={loadData} onDirtyChange={setListDirty} />

            {notFound && <p className="text-sm text-gray-600">{t('exemplarImages.notFound')}</p>}

            {selected && !notFound && (
              <ExemplarMaterial key={selected} registerOrderDraft={registerOrderDraft}
                observationCount={selected ? data.observations?.[selected] ?? 0 : 0}
                tabParam={searchParams.get('tab')} onTab={setTab}
                workId={workId} selected={selected} data={data} manifest={manifest}
                canEdit={canEdit} canCompare={canCompare} imageToken={imageToken} authToken={authToken}
                onOpen={openItem}
                onCompare={(seqKey, i) => openCompare(seqKey, seqs.find(q => q.key === seqKey)?.items[i])}
                onManifest={m => { if (selectedExemplar) { manifestSeq.current++; setManifestState({ eid: selectedExemplar.id, m }); } void loadData(); }}
                onImported={() => { if (selectedExemplar) void loadManifest(selectedExemplar.id); void loadData(); }}
                pageComments={notes.page_comments} />
            )}
          </div>
        )}
      </div>

      {open && data && (
        <ExemplarImageModal title={modalTitle} sequence={open.seq} index={open.index}
          onIndex={i => setImage(open.seq.items[i]?.key ?? null)} onClose={() => setImage(null)}
          sourceLine={sourceLine} pageNumbers={data.page_numbers} sign={u => withImageToken(u, imageToken)}
          shareUrl={shareUrl('image', open.seq.items[open.index].key)} noteProps={noteProps}
          onCompare={canCompare ? () => openCompare(open.seq.kind === 'pages' ? PAGES_KEY : open.seq.key,
            open.seq.items[open.index]) : undefined} />
      )}
      {cmpSides && compareSeqs && (
        <ExemplarCompareModal title={title} sequences={compareSeqs} seqLabel={seqLabel}
          left={cmpSides[0]} right={cmpSides[1]} onChange={setCompare} canEdit={canEdit}
          onSavePair={canEdit ? savePair : undefined} onClose={closeCompare}
          sign={u => withImageToken(u, imageToken)} noteProps={noteProps}
          shareUrl={shareUrl('cmp', compareParam(compareRefOf(cmpSides[0], compareSeqs),
            compareRefOf(cmpSides[1], compareSeqs)))} />
      )}
      <UnsavedChangesDialog {...dialogProps} />
    </div>
  );
};

export default ExemplarPage;
