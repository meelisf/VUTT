import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { useAdminImageTicket } from '../hooks/useAdminImageTicket';
import { hasAgentAccess, isAtLeast } from '../utils/roleUtils';
import { useTranslation } from 'react-i18next';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { parseFocusParam, buildBackToEditorPath } from '../utils/manageDeeplink';
import { ArrowLeft, Plus, Loader2, Wrench, AlertTriangle, Upload, RefreshCw } from 'lucide-react';
import Header from '../components/Header';
import ConfirmModal from '../components/ConfirmModal';
import UnsavedChangesDialog from '../components/UnsavedChangesDialog';
import { useUnsavedChangesGuard } from '../hooks/useUnsavedChangesGuard';
import PageImageEditorModal from '../components/PageImageEditorModal';
import { useUser } from '../contexts/UserContext';
import { useConfirm, useNotify } from '../contexts/FeedbackContext';
import { useImageToken } from '../contexts/ImageTokenContext';
import { ApiError } from '../services/apiClient';
import {
  addWorkPages,
  applyReocrResults,
  startWorkPageOps,
  getWorkPageOpsStatus,
  PageOpsStatus,
  WorkJobKind,
  addWorkPdf,
  deleteWork,
  deleteWorkPages,
  DeletedWorkPage,
  discardReocrResults,
  getDeletedWorkPages,
  getModifiedImages,
  getReocrStatus,
  getWorkMetadata,
  getWorkPages,
  getWorkExemplars,
  ModifiedImage,
  reorderWorkPages,
  replaceWorkPageImage,
  restoreDeletedWorkPage,
  cancelReocrJob,
  startReocrBatch,
  WorkPageInfo,
} from '../services/workApi';
import { restoreOriginalPageImage, RestoreResult } from '../services/pageService';
import { useGeminiEnabled } from '../hooks/useGeminiEnabled';
import { pollUntil, useJobPoll } from '../hooks/useJobPoll';
import { naturalCompare } from '../utils/naturalSort';
import { planChunks } from '../utils/bulkAddChunks';
import { computeBlockMoveOrder, VisiblePage } from '../utils/blockReorder';
import PageCard from './manage/PageCard';
import PartsTab from './manage/parts/PartsTab';
import { initialManageTab, tabSwitch, type ManageTab } from './manage/partsModel';
import PageActionBar from './manage/PageActionBar';
import ScanOriginRow from './manage/ScanOriginRow';
import {
  PendingPageOps, clearPendingAdjust, pendingCount, pruneMissing, rotatePending, setPendingEdit,
  dropApplied, setPendingSplit, setPendingSplitX, toRequest,
} from './manage/pageOpsPlan';
import { jobConflictAction, resumeFollower } from './manage/jobKind';
import { afterToAnchor, classifyAddFiles } from './manage/addFiles';
import type { PageAdjust } from './upload/types';
import { clampSplitX } from '../components/pagePrep/geometry';
import { mapReocrState, selectableNoTextFiles, applicableReocrPages, ReocrStatusResponse } from '../utils/reocrStatus';
import { ruhmita } from './manage/trashGrouping';
import TrashDeletedPages from './manage/TrashDeletedPages';
import TrashModifiedImages from './manage/TrashModifiedImages';
import TrashSplitRemnants from './manage/TrashSplitRemnants';
import ExemplarOriginSelect from './manage/ExemplarOriginSelect';
import type { Exemplar } from '../types';
import ExemplarProposalsTab from './manage/exemplars/ExemplarProposalsTab';
import { listExemplarProposals } from '../services/exemplarProposalsApi';
import { bumpWorkImageEpoch } from '../utils/workImageEpoch';
import { IMAGE_BASE_URL } from '../config';
import { LineBoxesIcon } from '../components/icons';
import LineBoxReviewModal from './manage/lineBoxes/LineBoxReviewModal';
import {
  LineBoxSummary, cancelLineBoxes, estimateLineBoxes, getLineBoxSummary, lineBoxRunBody, startLineBoxes,
} from '../services/lineBoxApi';

const CHUNK_MAX_FILES = 20;
const CHUNK_MAX_BYTES = 200 * 1024 * 1024;

type PageInfo = WorkPageInfo;
type DeletedPage = DeletedWorkPage;

type ActiveTab = ManageTab;

const WorkManage: React.FC = () => {
  const { t, i18n } = useTranslation(['workspace', 'common']);
  const notify = useNotify();
  const askConfirm = useConfirm();
  // Lehetoiming eemaldas rippuvad eksemplari pildipaarid (ADR 0079 p 3) — ütle seda.
  const notifyPairsRemoved = (count?: number) => {
    if (count && count > 0) notify(t('manage.pairsRemoved', { count }), 'warning');
  };
  const { workId } = useParams<{ workId: string }>();
  const navigate = useNavigate();
  const { user, authToken } = useUser();
  const imageTicket = useAdminImageTicket(workId ? `work:${workId}` : null, authToken);
  const [searchParams] = useSearchParams();
  const focus = parseFocusParam(searchParams.get('focus'));
  const focusedCardRef = useRef<HTMLDivElement | null>(null);
  const [highlightedNum, setHighlightedNum] = useState<number | null>(null);
  const handledFocusRef = useRef<number | null>(null);

  // „Osad" on esimene ja vaikimisi aktiivne (#464): lehtede haldus on teisejärguline,
  // sest põhitöö (poolitus jms) tehakse juba sisestamisel.
  const [activeTab, setActiveTab] = useState<ActiveTab>(() => initialManageTab(focus, searchParams.get('tab')));
  const [partsDirty, setPartsDirty] = useState(false);
  const partsSaveRef = useRef<() => Promise<boolean>>(async () => true);
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [workTitle, setWorkTitle] = useState('');

  // Pildi asendamine
  const [replaceError, setReplaceError] = useState<string | null>(null);
  const [replaceSuccess, setReplaceSuccess] = useState<string | null>(null);
  const [thumbCacheBust, setThumbCacheBust] = useState<number>(Date.now());
  // Pildimuutus: halduse pisipildid JA töölaud (sama failinimi, uus sisu — workImageEpoch.ts).
  const markImagesChanged = () => {
    const now = Date.now();
    setThumbCacheBust(now);
    bumpWorkImageEpoch(workId, now);
  };

  // Lehekülje lisamine
  const [showAddForm, setShowAddForm] = useState(false);
  const [addAfterPage, setAddAfterPage] = useState<number>(-1);
  // Eksemplarid (ADR 0076): uue pildi päritolu on eksemplaridega teosel kohustuslik.
  const [exemplars, setExemplars] = useState<Exemplar[]>([]);
  const [addOrigin, setAddOrigin] = useState('');
  const [addFiles, setAddFiles] = useState<File[]>([]);
  const [showAllNames, setShowAllNames] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<{ done: number; total: number } | null>(null);
  const cancelRef = useRef(false);
  const [addingPage, setAddingPage] = useState(false);
  const [addPageError, setAddPageError] = useState<string | null>(null);
  const [addPageResult, setAddPageResult] = useState<string | null>(null);
  // PDF-i renderduse edenemine (ADR 0074) — eraldi piltide üleslaadimise tükkidest.
  const [pdfProgress, setPdfProgress] = useState<{ done: number; total: number } | null>(null);
  // Äsja PDF-ist lisatud lehed: vaate olek, ei salvestata.
  const [highlightedFiles, setHighlightedFiles] = useState<Set<string>>(new Set());
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Prügikast (kustutatud leheküljed)
  const [trashPages, setTrashPages] = useState<DeletedPage[]>([]);
  const [trashLoading, setTrashLoading] = useState(false);
  const [trashLoaded, setTrashLoaded] = useState(false);
  const [trashError, setTrashError] = useState<string | null>(null);
  const [restoringPage, setRestoringPage] = useState<string | null>(null);
  const [restoreMessage, setRestoreMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [modifiedImages, setModifiedImages] = useState<ModifiedImage[]>([]);
  const [restoringOriginal, setRestoringOriginal] = useState<string | null>(null);

  // Lehekülgede järjekorra muutmine
  const [draftPositions, setDraftPositions] = useState<Record<string, number>>({});
  const [reorderSaving, setReorderSaving] = useState(false);
  const [reorderError, setReorderError] = useState<string | null>(null);
  const [discardConfirmOpen, setDiscardConfirmOpen] = useState(false);
  const [reorderConfirmOpen, setReorderConfirmOpen] = useState(false);

  // Ootel pöörded/poolitused (#431, ADR 0050) — võti on failinimi
  const [pendingOps, setPendingOps] = useState<PendingPageOps>({});
  const [splitPercent, setSplitPercent] = useState('50');
  const [pageOpsSaving, setPageOpsSaving] = useState(false);
  const [pageOpsError, setPageOpsError] = useState<string | null>(null);
  const [pageOpsConfirmOpen, setPageOpsConfirmOpen] = useState(false);
  const [pageOpsResult, setPageOpsResult] = useState<string | null>(null);
  // Taustatöö edenemine (#431): null = tööd ei jälgita.
  const [pageOpsProgress, setPageOpsProgress] = useState<{ done: number; total: number } | null>(null);
  const pageOpsPollAlive = useRef(true);
  useEffect(() => { pageOpsPollAlive.current = true; return () => { pageOpsPollAlive.current = false; }; }, []);
  const pollJob = useJobPoll();

  // Reatuvastus (#897): koondvaade laetakse lehe avamisel ja töö lõpus (mitte igal renderdusel).
  const [lineBoxSummary, setLineBoxSummary] = useState<LineBoxSummary | null>(null);
  const [lineBoxProgress, setLineBoxProgress] = useState<{ done: number; total: number } | null>(null);
  const [lineBoxBusy, setLineBoxBusy] = useState(false);
  // Katkestus saadetud: nupp keelatud kuni töö lõpuni (topeltklõps ei saada teist päringut).
  const [lineBoxCancelling, setLineBoxCancelling] = useState(false);
  const [lineBoxReviewOpen, setLineBoxReviewOpen] = useState(false);

  // Hulgivalik + liigutamine
  const [selectedFiles, setSelectedFiles] = useState<Set<string>>(new Set());
  const [moveTarget, setMoveTarget] = useState('');
  const lastSelectedIndexRef = useRef<number | null>(null);
  // Bulk-kustutus
  const [bulkDeleteConfirm, setBulkDeleteConfirm] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [bulkDeleteError, setBulkDeleteError] = useState<string | null>(null);

  // Re-OCR batch staatus + käivitus
  const [reocrStatus, setReocrStatus] = useState<ReocrStatusResponse | null>(null);
  const [ocrModel, setOcrModel] = useState<'print' | 'hand'>('print');
  const [batchConfirm, setBatchConfirm] = useState(false);
  const [batchError, setBatchError] = useState<string | null>(null);
  // Kumb pakkuja käivitatakse — valitakse nupu klõpsul, enne kinnitusdialoogi avamist
  const [batchProvider, setBatchProvider] = useState<'loss' | 'gemini'>('loss');
  // Batchi katkestamine (#217)
  const [batchCancelConfirm, setBatchCancelConfirm] = useState(false);
  const [batchCancelling, setBatchCancelling] = useState(false);
  const [reocrPollNonce, setReocrPollNonce] = useState(0); // batch-käivitusel taaskäivitab poll-effecti

  // Ootel re-OCR tulemuste hulgi-tegevused (kinnitus avaneb inline, nagu bulkDelete)
  const [pendingConfirm, setPendingConfirm] = useState<'apply' | 'discard' | null>(null);
  const [pendingBusy, setPendingBusy] = useState(false);
  const [pendingError, setPendingError] = useState<string | null>(null);
  const [pendingResult, setPendingResult] = useState<string | null>(null);

  // Teose kustutamine
  const [deleteWorkConfirm, setDeleteWorkConfirm] = useState(false);
  const [deleteWorkInput, setDeleteWorkInput] = useState('');
  const [deletingWork, setDeletingWork] = useState(false);
  const [deleteWorkError, setDeleteWorkError] = useState<string | null>(null);

  // Pildi HMAC token piiratud teoste allalaadimiseks
  const [editorTarget, setEditorTarget] = useState<{ index: number } | null>(null);

  const MIN_COLS = 3;
  const MAX_COLS = 10;
  const [gridCols, setGridCols] = useState(5);

  const isAdmin = isAtLeast(user?.role, 'admin');
  // Gemini pakkuja: nupp nähtav ainult siis, kui roll JA serveripoolne seadistus lubavad
  // (frontend-kontroll on mugavus, backend jõustab superadmin-nõude uuesti).
  const isSuperadmin = isAtLeast(user?.role, 'superadmin');
  // Agendi ettepanekud: superadmin või agendi lipuga admin (#869).
  const agentAccess = hasAgentAccess(user);
  const geminiEnabled = useGeminiEnabled(authToken, isSuperadmin);

  useEffect(() => {
    if (user && !isAdmin) {
      navigate(`/work/${workId}/1`);
    }
  }, [user, isAdmin, workId, navigate]);

  const loadPages = async (): Promise<string[]> => {
    if (!workId || !authToken) return [];
    setLoading(true);
    setLoadError(null);
    // Eksemplarid koos lehtedega: lehetoiming võib erandlehed muuta. Viga ei takista
    // lehtede laadimist — server lükkab päritoluta pildi siis ise tagasi.
    getWorkExemplars(workId, authToken).then((d) => setExemplars(d.exemplars || [])).catch(() => {});
    try {
      const data = await getWorkPages(workId, authToken);
      if (data.status === 'success') {
        const loaded: PageInfo[] = data.pages || [];
        setPages(loaded);
        return loaded.map(p => p.lehekylje_pilt.split('/').pop() ?? '');
      } else {
        setLoadError(t('manage.loadError'));
      }
    } catch (e) {
      setLoadError(t('manage.loadError'));
    } finally {
      setLoading(false);
    }
    return [];
  };

  const loadTrashPages = async () => {
    if (!workId || !authToken) return;
    setTrashLoading(true);
    setTrashError(null);
    try {
      const data = await getDeletedWorkPages(workId, authToken);
      if (data.status === 'success') {
        setTrashPages(data.pages || []);
        setTrashLoaded(true);
      } else {
        setTrashError(t('manage.trash.loadError'));
      }
      // Üks nupuvajutus laeb mõlemad plokid: kustutatud lehed JA muudetud pildid.
      const mi = await getModifiedImages(workId, authToken);
      setModifiedImages(mi.images ?? []);
    } catch {
      setTrashError(t('manage.trash.loadError'));
    } finally {
      setTrashLoading(false);
    }
  };


  useEffect(() => {
    if (!workId || !authToken) return;
    getWorkMetadata(workId, authToken)
      .then(d => {
        if (d.status === 'success') {
          setWorkTitle(d.metadata?.title || workId || '');
          // OCR-mudel tuletatakse teose tüübist (Q87167 = käsikiri → hand, muidu print),
          // sama loogika nagu upload_ops.py. Eraldi mudeli-valikut UI-s pole.
          setOcrModel(d.metadata?.type?.id === 'Q87167' ? 'hand' : 'print');
        }
      })
      .catch(() => {});
  }, [workId, authToken]);

  useEffect(() => {
    if (isAdmin) loadPages();
  }, [workId, authToken, isAdmin]);

  const loadLineBoxSummary = useCallback(() => {
    if (!workId || !authToken || !isAdmin) return;
    // Viga ei takista haldust: nupp ja märgid lihtsalt puuduvad.
    getLineBoxSummary(workId, authToken).then(setLineBoxSummary).catch(() => {});
  }, [workId, authToken, isAdmin]);
  useEffect(() => { loadLineBoxSummary(); }, [loadLineBoxSummary]);

  // Agendi eksemplari-ettepanekud (#703, agendi õigusega): vahekaart on nähtav, kui
  // teosel on ettepanekuid; nupul kinnitatavate ridade arv (olek tuleb serverist).
  const [exemplarProposalRows, setExemplarProposalRows] = useState<{ total: number; pending: number }>(
    { total: 0, pending: 0 });
  const loadExemplarProposalCount = useCallback(() => {
    if (!workId || !authToken || !agentAccess) return;
    listExemplarProposals(workId, authToken)
      .then(ps => {
        const rows = ps.flatMap(p => p.rows);
        setExemplarProposalRows({ total: rows.length,
          pending: rows.filter(r => r.review_state === 'pending').length });
      })
      .catch(() => {});
  }, [workId, authToken, agentAccess]);
  useEffect(() => { loadExemplarProposalCount(); }, [loadExemplarProposalCount]);
  const onExemplarProposalsChanged = () => {
    loadExemplarProposalCount();
    // Kinnitus võis lisada eksemplari — lehtede päritolu valikud kasutavad seda loendit.
    if (workId && authToken) getWorkExemplars(workId, authToken).then(d => setExemplars(d.exemplars || [])).catch(() => {});
  };

  // Pildi allkiri piiratud teoste pisipiltidele. Server-allkirja TTL on 1h
  // (public.py), seega `refresh` — muidu aeguks see pikalt lahti oleval
  // manage-lehel ja pisipildid jääksid 403-lõputusse retry'sse (allkiri on
  // src-is, PageThumbnail ei küsi seda ise uuesti). Värske allkiri → src muutub → reload.
  const imageToken = useImageToken(workId, { enabled: !!authToken && isAdmin, refresh: true });

  // Re-OCR koondstaatus: laeb korra (näitab .ocr-ootel märke), pollib ainult aktiivse batchi ajal.
  useEffect(() => {
    if (!workId || !authToken) return;
    let cancelled = false;
    // HTTP vead (nt 401/403 aegunud token, 404 puuduv teos) on lõplikud: ära
    // tee taustal lõputut ebaõnnestunud pollimist (pollUntil-i reegel).
    void pollUntil<ReocrStatusResponse>({
      request: () => getReocrStatus<ReocrStatusResponse>(workId, authToken),
      isRunning: (data) => !!data.progress?.active,
      onStatus: setReocrStatus,
      intervalMs: 4000,
      firstDelayMs: 0,
      retryMs: 6000,
      alive: () => !cancelled,
    });
    return () => { cancelled = true; };
  }, [workId, authToken, reocrPollNonce]);

  useEffect(() => {
    const init: Record<string, number> = {};
    pages.forEach(p => { init[p.filename] = p.page_num; });
    setDraftPositions(init);
  }, [pages]);

  const hasReorderChanges = pages.some(p => draftPositions[p.filename] !== p.page_num);

  // Ootel toiming lehel, mis vahepeal kadus (redaktoris poolitatud, kustutatud),
  // ei tohi „Rakenda" peale serverisse jõuda — server lükkaks terve paki tagasi.
  useEffect(() => {
    setPendingOps((ops) => pruneMissing(ops, pages.map((p) => p.filename)));
  }, [pages]);

  const pageOpsCount = pendingCount(pendingOps);

  // Pildiredaktori poolitusjoon kirjutab samasse ootel plaani (joon püsib
  // üle modaali sulgemise, kaardil on sama joon). Stabiilne identiteet —
  // redaktori lohistuse kuulaja sõltub sellest.
  const handleEditorSplitChange = useCallback(
    (filename: string, change: { split: boolean; split_x: number | null }) => {
      setPendingOps((o) => (change.split
        ? setPendingSplitX(o, filename, change.split_x)
        : setPendingSplit(o, [filename], false)));
    },
    [],
  );
  const handleEditorEditChange = useCallback(
    (filename: string, rotate: number, adjust: PageAdjust | null) => {
      setPendingOps((o) => setPendingEdit(o, filename, rotate, adjust));
    },
    [],
  );
  const handleEditorAdjustClear = useCallback((filename: string) => {
    setPendingOps((o) => clearPendingAdjust(o, [filename]));
  }, []);
  // Üldjoon protsendina tekstiväljas (type="text", vt CLAUDE.md); kehtetu → 50 %.
  const splitX = (() => {
    const v = Number(splitPercent.replace(',', '.'));
    return Number.isFinite(v) && v > 0 && v < 100 ? clampSplitX(v / 100) : 0.5;
  })();

  // Nähtav (effective) järjekord: draft kui olemas, muidu serveri page_num.
  // Iga lehe nähtav number on tema indeks selles järjestuses + 1.
  // useMemo: tagab stabiilse identiteedi, et fookus-effect ei käivitu iga renderi järel.
  const visibleSorted = useMemo(() => {
    return [...pages].sort(
      (a, b) => (draftPositions[a.filename] ?? a.page_num) - (draftPositions[b.filename] ?? b.page_num)
    );
  }, [pages, draftPositions]);

  const visiblePages: VisiblePage[] = useMemo(() => {
    return visibleSorted.map((p, i) => ({ filename: p.filename, visiblePageNum: i + 1 }));
  }, [visibleSorted]);

  const visibleNumByFile: Record<string, number> = useMemo(() => {
    const map: Record<string, number> = {};
    visiblePages.forEach((vp) => { map[vp.filename] = vp.visiblePageNum; });
    return map;
  }, [visiblePages]);

  // Fookus-effect: kerib ja tõstab esile fookus-kaardi ainult esmasel laadimisel.
  // handledFocusRef guard väldib korduvat kerimist ka React StrictMode kahekordse
  // effect-käivituse ja kasutaja hilisemate järjekorra-muudatuste korral.
  useEffect(() => {
    if (focus == null) return;
    if (loading) return;                           // oota kuni lehed laetud
    if (handledFocusRef.current === focus) return; // ainult kord (sh StrictMode)
    // Kontrolli, et fookus-leht on nähtavas listis
    const exists = Object.values(visibleNumByFile).includes(focus);
    if (!exists) { handledFocusRef.current = focus; return; }
    handledFocusRef.current = focus;
    // Keri pärast renderit (aspect-[3/4] → kõrgused stabiilsed, üks rAF piisab)
    requestAnimationFrame(() => {
      focusedCardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    setHighlightedNum(focus);
    const tid = setTimeout(() => setHighlightedNum(null), 2000);
    return () => clearTimeout(tid);
  }, [focus, loading, visibleNumByFile]);

  // Mitme lehe asukoht erineb salvestatud (serveri) järjekorrast
  const changedCount = pages.filter((p) => (draftPositions[p.filename] ?? p.page_num) !== p.page_num).length;

  // Liigutamise eelvaade/valideerimine (sama util mis submit)
  const moveResult = selectedFiles.size > 0
    ? computeBlockMoveOrder(visiblePages, selectedFiles, moveTarget)
    : null;

  // Vea-vihje (selgitab, miks "Liiguta" on keelatud). Positiivset eelvaadet ei kuva —
  // ruudustik ise on WYSIWYG eelvaade. JSX-i pesastatud narrowing ei tööta usaldusväärselt,
  // seega arvuta tekst komponendi kehas (`in`-operaator kitsendab usaldusväärselt).
  let moveHintText: string | null = null;
  if (moveResult && 'reason' in moveResult) {
    if (moveResult.reason === 'anchorInSelection') {
      moveHintText = t('manage.move.anchorInSelection', { end: pages.length + 1 });
    } else if (moveResult.reason === 'invalidTarget') {
      moveHintText = t('manage.move.invalidTarget');
    }
  }

  // Hõljuv alumine tegevusriba nähtav ainult lehekülgede tabis, kui on valik
  // VÕI salvestamata järjekorra-muudatus. Kasutatakse nii sisu alaserva padding'uks
  // (et viimane pisipiltide rida ei jää riba taha) kui riba renderdamiseks.
  const showActionBar = activeTab === 'pages' && (selectedFiles.size > 0 || hasReorderChanges || pageOpsCount > 0 || pageOpsSaving);

  // Vali/tühista; shift = vahemik viimasest ankrust nähtaval järjekorral
  const handleToggle = (filename: string, shiftKey: boolean) => {
    const idx = visiblePages.findIndex((vp) => vp.filename === filename);
    // Loe ankur ENNE setState'i: updater jookseb hiljem (render-faasis), aga
    // lastSelectedIndexRef.current kirjutatakse üle juba allpool — kui updater loeks
    // refi laisalt, näeks ta uut idx-i ja vahemik kahaneks üheks elemendiks.
    const anchor = lastSelectedIndexRef.current;
    setSelectedFiles((prev) => {
      const next = new Set(prev);
      if (shiftKey && anchor !== null) {
        const [lo, hi] = [anchor, idx].sort((a, b) => a - b);
        for (let i = lo; i <= hi; i++) next.add(visiblePages[i].filename);
      } else {
        if (next.has(filename)) next.delete(filename); else next.add(filename);
      }
      return next;
    });
    lastSelectedIndexRef.current = idx;
  };

  const handleSelectAll = () => setSelectedFiles(new Set(pages.map((p) => p.filename)));
  const handleClearSelection = () => { setSelectedFiles(new Set()); lastSelectedIndexRef.current = null; };

  const handleSelectNoText = () =>
    setSelectedFiles(new Set(selectableNoTextFiles(pages, reocrStatus)));

  const selectedWithTextCount = Array.from(selectedFiles)
    .filter((fn) => pages.find((p) => p.filename === fn)?.has_text).length;

  const handleBatchReocr = async () => {
    if (!workId || !authToken || selectedFiles.size === 0) return;
    setBatchError(null);
    try {
      await startReocrBatch(workId, authToken, {
        page_filenames: Array.from(selectedFiles),
        material_type: ocrModel,
        provider: batchProvider,
      });
      setBatchConfirm(false);
      handleClearSelection();
      // Nonce bump taaskäivitab poll-effecti (alustab pollimist), mis teeb ise status-fetchi
      setReocrPollNonce((n) => n + 1);
    } catch (e: any) {
      setBatchError(e.message || t('manage.reocr.error'));
    }
  };

  const handleCancelBatch = async () => {
    const jobId = reocrStatus?.active_job_id;
    if (!authToken || !jobId) return;
    setBatchCancelling(true);
    setBatchError(null);
    try {
      await cancelReocrJob(jobId, authToken);
      setBatchCancelConfirm(false);
      // Nonce bump: status-fetch näitab, et aktiivset tööd enam pole
      setReocrPollNonce((n) => n + 1);
    } catch (e: any) {
      setBatchError(e.message || t('manage.reocr.cancelFailed'));
    } finally {
      setBatchCancelling(false);
    }
  };

  // Rakendatavad lehed: KÕIK selle teose ootel tulemused (vt applicableReocrPages)
  const applicable = applicableReocrPages(pages, reocrStatus);

  const handleApplyAll = async () => {
    if (!workId || !authToken || applicable.filenames.length === 0) return;
    setPendingBusy(true);
    setPendingError(null);
    try {
      const res = await applyReocrResults(workId, authToken, applicable.filenames);
      const applied = res.applied?.length ?? 0;
      const failed = res.failed?.length ?? 0;
      let msg = failed > 0
        ? t('manage.reocr.pending.appliedPartial', { applied, failed })
        : t('manage.reocr.pending.applied', { count: applied });
      if (res.git_committed === false) msg += ` ${t('manage.reocr.pending.gitWarning')}`;
      if (res.meili_synced === false) msg += ` ${t('manage.reocr.pending.indexPending')}`;
      setPendingResult(msg);
      setPendingConfirm(null);
      await loadPages();                 // has_text uueneb
      setReocrPollNonce((n) => n + 1);   // staatus uueneb (ootel loend tühjeneb)
    } catch (e: any) {
      setPendingError(e.message || t('manage.reocr.pending.applyError'));
    } finally {
      setPendingBusy(false);
    }
  };

  const handleDiscardAll = async () => {
    if (!workId || !authToken || applicable.filenames.length === 0) return;
    setPendingBusy(true);
    setPendingError(null);
    try {
      const res = await discardReocrResults(workId, authToken, applicable.filenames);
      setPendingResult(t('manage.reocr.pending.discarded', { count: res.discarded?.length ?? 0 }));
      setPendingConfirm(null);
      setReocrPollNonce((n) => n + 1);
    } catch (e: any) {
      setPendingError(e.message || t('manage.reocr.pending.discardError'));
    } finally {
      setPendingBusy(false);
    }
  };

  // Liiguta plokk: kirjuta uus order draftPositions-i (ei salvesta veel serverisse)
  const handleMove = () => {
    if (!moveResult || !moveResult.ok) return;
    const next: Record<string, number> = {};
    moveResult.order.forEach((fn, i) => { next[fn] = i + 1; });
    setDraftPositions(next);
    setMoveTarget('');
    // valik jääb alles (samad failid, uues asukohas)
  };

  // Tühista kõik salvestamata järjekorra muudatused
  const applyDiscardReorder = () => {
    const init: Record<string, number> = {};
    pages.forEach((p) => { init[p.filename] = p.page_num; });
    setDraftPositions(init);
    setDiscardConfirmOpen(false);
  };

  const handleDiscardReorder = () => {
    if (changedCount > 2) { setDiscardConfirmOpen(true); return; }
    applyDiscardReorder();
  };

  /**
   * Salvestab järjekorra ILMA kinnituseta. Kasutab nii nupu-handler (mis küsib
   * kinnituse enne) kui ka salvestamata muudatuste dialoog — muidu hüppaks
   * dialoogi "Salvesta ja jätka" peale teine kinnitus ette.
   *
   * Tagastab `true` ainult siis, kui salvestus õnnestus.
   */
  const saveReorder = async (): Promise<boolean> => {
    if (!workId || !authToken) return false;
    setReorderConfirmOpen(false);

    // Sorteeri pages draftPositions järgi, võta filename järjekord
    const sorted = [...pages].sort((a, b) => {
      const pa = draftPositions[a.filename] ?? a.page_num;
      const pb = draftPositions[b.filename] ?? b.page_num;
      return pa - pb;
    });
    const order = sorted.map(p => p.filename);

    setReorderSaving(true);
    setReorderError(null);
    try {
      await reorderWorkPages(workId, authToken, order);
      await loadPages();
      // Salvestus = commit → tühjenda valik (uue protsessi eeldus). NB: Liiguta
      // (mustand) EI tühjenda, et saaks sama plokki uuesti liigutada.
      handleClearSelection();
      return true;
    } catch (e: any) {
      setReorderError(e.message || t('manage.reorderError'));
      return false;
    } finally {
      setReorderSaving(false);
    }
  };

  const handleReorderSave = () => { setReorderConfirmOpen(true); };

  /**
   * Jälgib teose taustatööd kuni lõpuni (#431, ADR 0074). Pakk-poolitus või PDF-i
   * renderdus võib kesta minuteid — riba näitab „12 / 65 lehte". Lõpu käsitlus
   * sõltub liigist: ainult lehetoimingute lõpp puudutab ootel plaani.
   */
  const followJob = async (kind: WorkJobKind, total: number): Promise<boolean> => {
    if (!workId || !authToken) return false;
    const isPdf = kind === 'add_pdf';
    const isLines = kind === 'line_boxes';
    if (isPdf) {
      setAddingPage(true);
      setUploadProgress(null);
      setPdfProgress({ done: 0, total });
    } else if (isLines) {
      setLineBoxProgress({ done: 0, total });
    } else {
      setPageOpsSaving(true);
      setPageOpsProgress({ done: 0, total });
    }
    let ok = false;
    let keep: Pick<PageOpsStatus, 'applied' | 'transformed'> | null = null;
    let inserted: string[] = [];
    try {
      const res = await pollJob<PageOpsStatus>({
        request: () => getWorkPageOpsStatus(workId, authToken),
        isRunning: (st) => st.state === 'running',
        onStatus: (st) => {
          if (st.state !== 'running') return;
          const p = { done: st.done ?? 0, total: st.total ?? total };
          if (isPdf) setPdfProgress(p);
          else if (isLines) setLineBoxProgress(p);
          else setPageOpsProgress(p);
        },
        intervalMs: 1000,
      });
      if (res.kind === 'cancelled') return false;
      // Olekut ei saanud lugeda (HTTP-viga või korduv võrgutõrge): töö võib
      // serveris veel käia — tulemust ei tea, käsitlus nagu katkestusel.
      const st = res.kind === 'finished' ? res.status : null;
      const lost = t(st ? 'manage.pageOps.interrupted' : 'manage.pageOps.statusUnavailable');
      if (isPdf) {
        if (st?.state === 'done') {
          inserted = (st.result?.inserted ?? []).map((it) => it.filename);
          setAddPageResult(t('manage.addPdf.done', { count: inserted.length }));
          ok = true;
        } else if (st?.state === 'error') {
          setAddPageError(st.code === 'anchor_missing'
            ? t('manage.addPdf.anchorMissing')
            : (st.error || t('manage.addPageError')));
        } else {
          setAddPageError(lost);
        }
      } else if (isLines) {
        // Katkestus ei ole viga: tehtud lehed on salvestatud — näita, mis jõudis valmis.
        if (st?.state === 'done' || st?.state === 'cancelled') {
          const r = st.result ?? {};
          const counts = {
            done: r.done ?? 0, empty: r.empty ?? 0, incomplete: r.incomplete ?? 0,
            blocked: r.blocked?.length ?? 0, failed: r.failed?.length ?? 0,
          };
          const clean = counts.incomplete + counts.blocked + counts.failed === 0;
          if (st.state === 'done') {
            notify(t('manage.lineBoxes.done', counts), clean ? 'success' : 'warning');
            ok = true;
          } else {
            notify(t('manage.lineBoxes.cancelled', counts), 'warning');
          }
        } else if (st?.state === 'error') {
          notify(st.error || t('manage.lineBoxes.error'));
        } else {
          notify(lost);
        }
      } else if (st?.state === 'done') {
        const r = st.result ?? {};
        setPageOpsResult(t('manage.pageOps.done', { rotated: r.rotated ?? 0, adjusted: r.adjusted ?? 0, split: r.split ?? 0 }));
        notifyPairsRemoved(r.pairs_removed);
        ok = true;
      } else if (st?.state === 'error') {
        setPageOpsError(st.error || t('manage.pageOps.error'));
        if (st.applied) keep = { applied: st.applied, transformed: st.transformed ?? [] };
      } else {
        setPageOpsError(lost);
      }
    } finally {
      if (pageOpsPollAlive.current) {
        if (isPdf) {
          // Lisatud lehed jäävad valituks ja esile: pööre, poolitus ja OCR
          // käivad kohe nende peal. Ootel lehetoimingute plaani EI puudutata.
          await loadPages();
          if (ok) {
            setSelectedFiles(new Set(inserted));
            setHighlightedFiles(new Set(inserted));
            closeAddForm();
          }
          setPdfProgress(null);
          setAddingPage(false);
        } else if (isLines) {
          // Reatuvastus ei muuda lehti ega pilte: ootel plaani, valikut ja
          // pisipilte EI puudutata — ainult märgid värskendatakse.
          loadLineBoxSummary();
          setLineBoxProgress(null);
          setLineBoxCancelling(false);
        } else {
          // Vea korral jääb tegemata osa plaanist alles (server ütleb, mis tehti) —
          // sadade lehtede uuesti märkimine oli 2026-10-12 tegelik kahju. Kui
          // server seda ei tea (katkestus, ootamatu viga), plaan tühjaks: osaliselt
          // tehtud pööre oleks uuel „Rakenda"-l teist korda pööratud.
          const k = keep;
          setPendingOps((ops) => (k ? dropApplied(ops, k.applied ?? [], k.transformed ?? []) : {}));
          handleClearSelection();
          await loadPages();
          markImagesChanged();
          // Pööre/kärbe/poolitus muudab pilte → reakastide märgid võivad aeguda.
          loadLineBoxSummary();
          setPageOpsProgress(null);
          setPageOpsSaving(false);
        }
      }
    }
    return ok;
  };

  /** Käivitab ootel pöörded ja poolitused taustatööna (kinnituse järel). */
  const savePageOps = async (retried = false): Promise<boolean> => {
    if (!workId || !authToken || pageOpsCount === 0) return false;
    setPageOpsConfirmOpen(false);
    setPageOpsError(null);
    setPageOpsResult(null);
    try {
      const r = await startWorkPageOps(workId, authToken, toRequest(pendingOps, splitX));
      return await followJob('page_ops', r.total);
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) {
        // Teose töö juba käib (teine sakk, topeltklikk) — jälgi ainult oma liiki.
        const st = await getWorkPageOpsStatus(workId, authToken).catch(() => null);
        const action = st ? jobConflictAction(st, 'page_ops') : 'other';
        if (action === 'follow') return await followJob('page_ops', st?.total ?? pageOpsCount);
        if (action === 'retry' && !retried) return await savePageOps(true);
        setPageOpsError(t('manage.jobs.otherRunning'));
        return false;
      }
      setPageOpsError(e?.message || t('manage.pageOps.error'));
      return false;
    }
  };

  /**
   * „Tuvasta read" (#897): valikuga valitud lehed uuesti (`redo`, olemasolev tulemus
   * asendatakse), muidu kõik tuvastust vajavad lehed. Kinnitus näitab hinnangut enne kulu.
   */
  const handleDetectLines = async (retried = false): Promise<void> => {
    if (!workId || !authToken) return;
    const body = lineBoxRunBody(selectedFiles);
    setLineBoxBusy(true);
    try {
      if (!retried) {
        const est = await estimateLineBoxes(workId, authToken, body);
        if (est.pages === 0) {
          notify(t('manage.lineBoxes.nothingToDo'), 'warning');
          return;
        }
        const message = [
          t('manage.lineBoxes.confirm', { count: est.pages, usd: est.estimate_usd.toLocaleString(i18n.language, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }),
          est.empty > 0 ? t('manage.lineBoxes.confirmEmpty', { count: est.empty }) : '',
          body.redo ? t('manage.lineBoxes.confirmRedo') : '',
        ].filter(Boolean).join(' ');
        const yes = await askConfirm({
          title: t('manage.lineBoxes.confirmTitle'), message, confirmText: t('manage.lineBoxes.confirmGo'),
        });
        if (!yes) return;
      }
      const r = await startLineBoxes(workId, authToken, body);
      setLineBoxBusy(false);
      await followJob('line_boxes', r.total);
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) {
        // Teose töö juba käib (teine sakk) — jälgi ainult oma liiki.
        const st = await getWorkPageOpsStatus(workId, authToken).catch(() => null);
        const action = st ? jobConflictAction(st, 'line_boxes') : 'other';
        if (action === 'follow') { setLineBoxBusy(false); await followJob('line_boxes', st?.total ?? 0); return; }
        if (action === 'retry' && !retried) { await handleDetectLines(true); return; }
        notify(t('manage.jobs.otherRunning'));
        return;
      }
      if (e instanceof ApiError && e.status === 400 && e.message === 'gemini_disabled') {
        notify(t('manage.lineBoxes.geminiDisabled'));
        return;
      }
      notify(e?.message || t('manage.lineBoxes.error'));
    } finally {
      setLineBoxBusy(false);
    }
  };

  const handleCancelLines = async () => {
    if (!workId || !authToken || lineBoxCancelling) return;
    setLineBoxCancelling(true);
    try {
      await cancelLineBoxes(workId, authToken);
      // Lõpu (olek `cancelled`) ja teate annab followJob; nupp jääb keelatuks.
    } catch {
      setLineBoxCancelling(false);   // katkestus ei läinud läbi → luba uuesti proovida
      notify(t('manage.lineBoxes.cancelError'), 'warning');
    }
  };

  // Lehe avamisel: kui selle teose töö juba käib (lehe värskendus keset tööd),
  // jätka jälgimist õige liigi jälgijaga, muidu tunduks, et midagi ei toimu.
  useEffect(() => {
    if (!workId || !authToken || !isAdmin) return;
    getWorkPageOpsStatus(workId, authToken)
      .then((st) => {
        const kind = resumeFollower(st);
        if (kind) void followJob(kind, st.total ?? 0);
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workId, authToken, isAdmin]);

  // Järjekorra mustand ja ootel pöörded/poolitused ei saa korraga olla (nupud
  // blokeerivad teineteist), seega salvestab dialoog selle, mis ootel on.
  // Osade vormi mustand (#464) käib sama dialoogi kaudu — teist confirm-varianti ei tehta.
  const { dialogProps, runGuarded } = useUnsavedChangesGuard({
    isDirty: partsDirty || changedCount > 0 || pageOpsCount > 0,
    onSave: partsDirty ? () => partsSaveRef.current() : pageOpsCount > 0 ? () => savePageOps() : saveReorder,
  });
  const switchTab = (tab: ActiveTab) => tabSwitch(partsDirty, runGuarded, () => setActiveTab(tab));

  const handleBulkDelete = async () => {
    if (!workId || !authToken || selectedFiles.size === 0) return;
    // base_name = pildifaili nimi ilma laiendita
    const baseNames = Array.from(selectedFiles).map((fn) => {
      const img = pages.find((p) => p.filename === fn)?.lehekylje_pilt.split('/').pop() ?? fn;
      return img.replace(/\.[^.]+$/, '');
    });
    setBulkDeleting(true);
    setBulkDeleteError(null);
    try {
      const res = await deleteWorkPages(workId, authToken, baseNames);
      notifyPairsRemoved(res.pairs_removed);
      await loadPages();
      if (trashLoaded) loadTrashPages();
      setSelectedFiles(new Set());
      setBulkDeleteConfirm(false);
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) {
        setBulkDeleteError(t('manage.bulkDelete.conflict'));
        await loadPages();
        setSelectedFiles(new Set());
      } else {
        setBulkDeleteError(e.message || t('manage.deletePageError'));
      }
    } finally {
      setBulkDeleting(false);
    }
  };

  // Asendab ühe lehe pildi. Viskab vea edasi, et kutsuja (redaktori-modaal)
  // saaks oma UI-s vea näidata ja eelvaadet mitte värskendada.
  const handleReplaceImage = async (file: File, pageNum: number, origin?: string) => {
    if (!workId || !authToken) throw new Error('Not authorized');
    setReplaceError(null);

    const data = await replaceWorkPageImage(workId, authToken, pageNum, file, origin);
    if (data.status !== 'success') throw new Error(t('manage.replaceError'));

    // Õnnestus: cache-bust (ka töölauale) + lehtede uuesti laadimine
    markImagesChanged();
    setReplaceSuccess(t('manage.replaceSuccess', { num: pageNum }));
    setTimeout(() => setReplaceSuccess(null), 4000);

    await loadPages();
  };

  const closeAddForm = () => {
    setShowAddForm(false);
    setAddFiles([]);
    setAddAfterPage(-1);
    setAddOrigin('');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  /** PDF-i lisamine taustatööna (ADR 0074): server renderdab, klient jälgib. */
  const handleAddPdf = async (file: File, retried = false) => {
    if (!workId || !authToken) return;
    setAddingPage(true);
    setAddPageError(null);
    setAddPageResult(null);
    setHighlightedFiles(new Set());
    try {
      const r = await addWorkPdf(workId, authToken, file, afterToAnchor(addAfterPage, pages), addOrigin || null);
      await followJob('add_pdf', r.total);
    } catch (e: any) {
      setAddingPage(false);
      if (e instanceof ApiError && e.status === 409) {
        const st = await getWorkPageOpsStatus(workId, authToken).catch(() => null);
        const action = st ? jobConflictAction(st, 'add_pdf') : 'other';
        if (action === 'follow') { await followJob('add_pdf', st?.total ?? 0); return; }
        if (action === 'retry' && !retried && st?.state !== 'idle') { await handleAddPdf(file, true); return; }
        // Töö ei käi → 409 tuli kadunud ankrust (leht kustutati/poolitati vahepeal).
        setAddPageError(action === 'other' ? t('manage.jobs.otherRunning') : t('manage.addPdf.anchorMissing'));
        await loadPages();
        return;
      }
      setAddPageError(e?.message || t('manage.addPageError'));
    }
  };

  const handleAddPage = async () => {
    if (!workId || !authToken || addFiles.length === 0) return;
    if (exemplars.length > 0 && !addOrigin) {
      setAddPageError(t('manage.exemplarOrigin.required'));
      return;
    }
    const picked = classifyAddFiles(addFiles);
    if (picked.kind === 'invalid') {
      setAddPageError(t(picked.reason === 'mixed' ? 'manage.addPdf.mixed' : 'manage.addPdf.multiplePdf'));
      return;
    }
    if (picked.kind === 'pdf') { await handleAddPdf(picked.file); return; }
    setAddingPage(true);
    setAddPageError(null);
    setAddPageResult(null);
    cancelRef.current = false;

    const sorted = [...addFiles].sort((a, b) => naturalCompare(a.name, b.name));
    // Iga tükk on backendis eraldi git-commit (tükkide-ülest atomaarsust ei ole):
    // vahepealse tüki viga jätab varasemad tükid sisse → kuvame addPagesPartialError.
    const chunks = planChunks(sorted, addAfterPage, CHUNK_MAX_FILES, CHUNK_MAX_BYTES);
    const total = sorted.length;
    let done = 0;
    let meiliWarned = false;
    setUploadProgress({ done: 0, total });

    try {
      for (const chunk of chunks) {
        // Tühistus on tüki-granulaarne: parajasti pooleliolev tükk jõuab veel
        // serverisse committida; katkestus rakendub alles järgmise tüki ees.
        if (cancelRef.current) break;
        const data = await addWorkPages(workId, authToken, chunk.files, chunk.afterPageNum, addOrigin || null);
        if (data.meili_warning) meiliWarned = true;
        done += chunk.files.length;
        setUploadProgress({ done, total });
      }

      await loadPages();
      if (!cancelRef.current) closeAddForm();
      if (meiliWarned && !cancelRef.current) setAddPageError(t('manage.addPagesMeiliWarning'));
    } catch (e: any) {
      await loadPages(); // peegelda osaline tulemus
      setAddPageError(t('manage.addPagesPartialError', { added: done, error: e.message }));
    } finally {
      setUploadProgress(null);
      setAddingPage(false);
    }
  };

  const handleRestorePage = async (filename: string) => {
    if (!workId || !authToken) return;
    setRestoringPage(filename);
    setRestoreMessage(null);
    try {
      const data = await restoreDeletedWorkPage(workId, authToken, filename);
      if (data.status === 'success') {
        setRestoreMessage({ text: t('manage.trash.restoreSuccess', { name: filename }), ok: true });
        setTrashPages(prev => prev.filter(p => p.filename !== filename));
        // Uuenda lehekülgede nimekirja
        await loadPages();
      } else {
        setRestoreMessage({ text: `${t('manage.trash.restoreError')}: ${data.detail || data.message || ''}`, ok: false });
      }
    } catch (e) {
      // 409 (nt poolituse jääk) kannab serveri `detail`-teksti — just see ütleb
      // kasutajale, MIKS kirjet ei taastata. Üldine sõnum peidaks selle ära.
      const detail = e instanceof ApiError ? e.message : null;
      setRestoreMessage({ text: detail || t('manage.trash.restoreError'), ok: false });
    } finally {
      setRestoringPage(null);
    }
  };

  // Taastab lehe pildi ._originals pristine versiooni (Halda-vaate "Muudetud
  // pildid" plokk). Käsitleb kõiki vastuse kujusid nagu pildiredaktor
  // (PageImageEditorModal.doRestoreOriginal): {"found": false} JA
  // {"success": true, "restored": false, "reason": "no_original"} EI OLE õnnestumine.
  const handleRestoreOriginal = async (filename: string) => {
    if (!workId || !authToken) return;
    setRestoringOriginal(filename);
    setRestoreMessage(null);
    try {
      const r = await restoreOriginalPageImage(workId, filename, authToken) as RestoreResult & { found?: boolean };
      if (r.found === false) {
        setRestoreMessage({ text: t('manage.trash.restoreError'), ok: false });
        return;
      }
      if (!r.restored && r.reason === 'no_original') {
        setRestoreMessage({ text: t('manage.editor.noOriginal'), ok: false });
        return;
      }
      // Taastamine EI muuda ._originals faili, seega `v` jääb samaks — muutub
      // `v_current`. Laadi loend uuesti (kustutatud lehed + muudetud pildid koos)
      // ja tõsta thumbCacheBust, sest lehekülgede loend ja pildiredaktor saavad
      // pildid pildiserverist ega tea sellest muudatusest midagi.
      await loadTrashPages();
      markImagesChanged();
    } catch {
      // Erinevalt `handleRestorePage`-ist viskab `restoreOriginalPageImage`
      // (pageService.ts) alati lihtsa `Error`-i, mitte `ApiError`-i — serveri
      // `detail` siia kunagi ei jõua, seega jääbki üldsõnum ainsaks võimaluseks.
      setRestoreMessage({ text: t('manage.trash.restoreError'), ok: false });
    } finally {
      setRestoringOriginal(null);
    }
  };

  const handleDeleteWork = async () => {
    if (!workId || !authToken) return;
    setDeletingWork(true);
    setDeleteWorkError(null);
    try {
      await deleteWork(workId, authToken);
      navigate('/');
    } catch {
      setDeleteWorkError(t('management.deleteWorkError'));
    } finally {
      setDeletingWork(false);
    }
  };

  if (!user) {
    return (
      <div className="min-h-screen bg-gray-50">
        <Header />
        <div className="flex items-center justify-center mt-24">
          <p className="text-gray-500">{t('common:errors.notLoggedIn', 'Logi sisse')}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Header />

      <div className={`max-w-4xl mx-auto px-4 py-8 ${showActionBar ? 'pb-36' : ''}`}>

        {/* Navigatsioon tagasi */}
        <div className="flex items-center gap-3 mb-6">
          <button
            onClick={() => navigate(buildBackToEditorPath(workId!, focus))}
            className="flex items-center gap-1.5 text-sm text-gray-600 hover:text-gray-900 transition-colors"
          >
            <ArrowLeft size={16} />
            {focus != null ? t('manage.backToPage', { n: focus }) : t('manage.backToWork')}
          </button>
        </div>

        {/* Pealkiri */}
        <div className="flex items-center gap-3 mb-6">
          <div className="p-2 bg-amber-100 rounded-lg">
            <Wrench size={20} className="text-amber-600" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-gray-900">{t('manage.title')}</h1>
            {workTitle && (
              <p className="text-sm text-gray-500 mt-0.5">{workTitle}</p>
            )}
          </div>
        </div>

        {/* Tabid */}
        <div className="flex gap-1 mb-6 border-b border-gray-200">
          <button
            onClick={() => switchTab('pages')}
            className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
              activeTab === 'pages'
                ? 'border-primary-600 text-primary-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t('manage.tabPages')}
            {pages.length > 0 && (
              <span className="ml-1.5 text-xs bg-gray-100 text-gray-500 px-1.5 py-0.5 rounded-full">
                {pages.length}
              </span>
            )}
          </button>
          <button
            onClick={() => switchTab('parts')}
            className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
              activeTab === 'parts'
                ? 'border-primary-600 text-primary-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t('manage.tabParts')}
          </button>
          {agentAccess && (exemplarProposalRows.total > 0 || activeTab === 'exemplars') && (
            <button
              onClick={() => switchTab('exemplars')}
              className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
                activeTab === 'exemplars'
                  ? 'border-primary-600 text-primary-700'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            >
              {t('manage.exemplarProposals.tab')}
              {exemplarProposalRows.pending > 0 && (
                <span className="ml-1.5 text-xs bg-amber-100 text-amber-800 px-1.5 py-0.5 rounded-full">
                  {exemplarProposalRows.pending}
                </span>
              )}
            </button>
          )}
          <button
            onClick={() => switchTab('replace')}
            className={`flex items-center gap-1.5 px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
              activeTab === 'replace'
                ? 'border-primary-600 text-primary-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            <RefreshCw size={14} />
            {t('manage.tabs.replace', 'Asenda leheküljed')}
          </button>
          <button
            onClick={() => tabSwitch(partsDirty, runGuarded, () => {
              setActiveTab('trash');
              if (!trashLoaded) loadTrashPages();
            })}
            className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
              activeTab === 'trash'
                ? 'border-primary-600 text-primary-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t('manage.tabTrash')}
            {trashLoaded && trashPages.length > 0 && (
              <span className="ml-1.5 text-xs bg-red-100 text-red-600 px-1.5 py-0.5 rounded-full">
                {trashPages.length}
              </span>
            )}
          </button>
        </div>

        {/* TAB: Leheküljed */}
        {activeTab === 'parts' && workId && (
          <PartsTab
            workId={workId}
            pages={pages}
            token={authToken}
            imageToken={imageToken}
            thumbCacheBust={thumbCacheBust}
            onDirtyChange={setPartsDirty}
            runGuarded={runGuarded}
            saveRef={partsSaveRef}
          />
        )}

        {activeTab === 'exemplars' && workId && agentAccess && (
          <ExemplarProposalsTab workId={workId} token={authToken} onChanged={onExemplarProposalsChanged} />
        )}

        {activeTab === 'pages' && (
          <div className="bg-white rounded-xl border border-gray-200 shadow-sm mb-6">
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
              <h2 className="font-semibold text-gray-800">{t('manage.pages')}</h2>
              <div className="flex items-center gap-3">
                {pages.length > 0 && selectedFiles.size < pages.length && (
                  <button onClick={handleSelectAll}
                    className="px-2 py-1 text-xs border border-gray-300 text-gray-600 rounded hover:bg-gray-50">
                    {t('manage.select.all')}
                  </button>
                )}
                {/* Reatuvastus (#897): käimasoleva töö edenemine + katkestus on nähtav
                    ALATI, kui töö käib — ka siis, kui koondvaade on aeglane või kukkus
                    (makstud töö peab olema katkestatav). Uus käivitus: Gemini seadistatud. */}
                {lineBoxProgress ? (
                    <span className="flex items-center gap-2 text-xs text-gray-600">
                      <Loader2 size={13} className="animate-spin" />
                      {t('manage.lineBoxes.progress', lineBoxProgress)}
                      <button type="button" onClick={handleCancelLines}
                        data-testid="line-boxes-cancel"
                        disabled={lineBoxCancelling}
                        className="px-2 py-1 border border-gray-300 text-gray-600 rounded hover:bg-red-50 hover:text-red-700 disabled:opacity-50">
                        {t('manage.lineBoxes.cancel')}
                      </button>
                    </span>
                ) : pages.length > 0 && lineBoxSummary?.gemini_enabled && (
                    <button type="button" onClick={() => { void handleDetectLines(); }}
                      data-testid="line-boxes-detect"
                      disabled={lineBoxBusy || pageOpsSaving || addingPage}
                      title={t('manage.lineBoxes.detectHint')}
                      className="flex items-center gap-1 px-2 py-1 text-xs border border-gray-300 text-gray-600 rounded hover:bg-gray-50 disabled:opacity-50">
                      {lineBoxBusy ? <Loader2 size={13} className="animate-spin" /> : <LineBoxesIcon size={13} />}
                      {t('manage.lineBoxes.detect')}
                    </button>
                )}
                {/* Ülevaatus: nähtav, kui mõnel lehel on tuvastus (olek ≠ missing). */}
                {isAdmin && !lineBoxProgress && pages.some((p) => {
                  const st = lineBoxSummary?.pages[p.filename]?.state;
                  return st && st !== 'missing';
                }) && (
                  <button type="button" onClick={() => setLineBoxReviewOpen(true)}
                    data-testid="line-boxes-review-open"
                    className="px-2 py-1 text-xs border border-gray-300 text-gray-600 rounded hover:bg-gray-50">
                    {t('manage.lineBoxes.openReview')}
                  </button>
                )}
                {pages.length > 0 && (
                  <button onClick={handleSelectNoText}
                    className="px-2 py-1 text-xs border border-amber-300 text-amber-700 rounded hover:bg-amber-50">
                    {t('manage.reocr.selectNoText')}
                  </button>
                )}
                <span className="text-sm text-gray-500">{pages.length} {t('manage.pagesCount', { count: pages.length })}</span>
              </div>
            </div>
            <ScanOriginRow workId={workId!} exemplars={exemplars} />

            {loading ? (
              <div className="flex items-center justify-center py-12 text-gray-400">
                <Loader2 size={24} className="animate-spin mr-2" />
                <span>{t('common:labels.loading')}</span>
              </div>
            ) : loadError ? (
              <div className="flex items-center gap-2 p-5 text-red-600">
                <AlertTriangle size={16} />
                <span className="text-sm">{loadError}</span>
              </div>
            ) : pages.length === 0 ? (
              <p className="p-5 text-sm text-gray-400">{t('manage.noPages')}</p>
            ) : (
              <>
                {/* Valiku/järjekorra tegevused on hõljuvas alumises ribas (PageActionBar) */}


                {/* Progress-kokkuvõte */}
                {reocrStatus?.progress && reocrStatus.progress.total > 0 && (
                  <div className="mx-4 mb-2 flex flex-wrap items-center gap-3 text-sm text-green-700">
                    <span>
                      {t('manage.reocr.progress', {
                        ready: reocrStatus.progress.ready,
                        total: reocrStatus.progress.total,
                        errors: reocrStatus.progress.errors,
                      })}
                    </span>
                    {/* Katkestamine (#217). `cancelled` EI OLE siin püsiv staatus:
                        pärast katkestamist aktiivne töö kaob ja riba lihtsalt ei
                        kuvata. Püsiv ajalugu elab Review-vaates. */}
                    {reocrStatus.progress.active && reocrStatus.active_job_id && (
                      batchCancelConfirm ? (
                        <span className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={handleCancelBatch}
                            disabled={batchCancelling}
                            className="rounded bg-red-600 px-2 py-1 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50"
                          >
                            {batchCancelling
                              ? t('manage.reocr.cancelling')
                              : t('manage.reocr.cancelConfirmYes')}
                          </button>
                          <button
                            type="button"
                            onClick={() => setBatchCancelConfirm(false)}
                            className="rounded border border-gray-300 px-2 py-1 text-xs text-gray-700 hover:bg-gray-100"
                          >
                            {t('common:buttons.cancel')}
                          </button>
                          <span className="text-xs text-gray-500">
                            {t('manage.reocr.cancelConfirm')}
                          </span>
                        </span>
                      ) : (
                        <button
                          type="button"
                          data-testid="cancel-batch"
                          onClick={() => setBatchCancelConfirm(true)}
                          className="rounded border border-gray-300 px-2 py-1 text-xs text-gray-600 hover:bg-red-50 hover:text-red-700"
                        >
                          {t('manage.reocr.cancelJob')}
                        </button>
                      )
                    )}
                  </div>
                )}

                {/* Ootel re-OCR tulemused: hulgi-rakendus / hulgi-tagasilükkamine.
                    Teose tasemel tegevus → siin, mitte valikupõhises PageActionBar-is. */}
                {applicable.filenames.length > 0 && (
                  <div className="mx-4 mb-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="text-sm text-amber-900">
                        {t('manage.reocr.pending.count', { count: applicable.filenames.length })}
                      </span>
                      <button
                        onClick={() => { setPendingConfirm('apply'); setPendingResult(null); }}
                        disabled={pendingBusy}
                        className="px-3 py-1 text-sm bg-green-600 hover:bg-green-700 disabled:opacity-50 text-white rounded"
                      >
                        {t('manage.reocr.pending.applyAll')}
                      </button>
                      <button
                        onClick={() => { setPendingConfirm('discard'); setPendingResult(null); }}
                        disabled={pendingBusy}
                        className="px-3 py-1 text-sm border border-gray-300 text-gray-600 rounded hover:bg-white disabled:opacity-50"
                      >
                        {t('manage.reocr.pending.discardAll')}
                      </button>
                    </div>

                    {pendingConfirm === 'apply' && (
                      <div className="mt-2 border-t border-amber-200 pt-2 text-sm text-amber-900">
                        <p>{t('manage.reocr.pending.confirmApply', { count: applicable.filenames.length })}</p>
                        {applicable.withTextCount > 0 && (
                          <p className="mt-1">
                            {t('manage.reocr.pending.confirmApplyWithText', { count: applicable.withTextCount })}
                          </p>
                        )}
                        {/* Ulatus on teose-, mitte partiipõhine (ADR 0029) — ütle
                            see välja, sest kaasa võivad tulla ka teise kasutaja
                            ootel tulemused. */}
                        <p className="mt-1 font-medium">{t('manage.reocr.pending.confirmScope')}</p>
                        <div className="mt-2 flex items-center gap-2">
                          <button onClick={handleApplyAll} disabled={pendingBusy}
                            className="px-3 py-1 text-sm bg-green-600 hover:bg-green-700 disabled:opacity-50 text-white rounded">
                            {pendingBusy ? <Loader2 size={13} className="animate-spin inline" /> : t('manage.reocr.pending.applyGo')}
                          </button>
                          <button onClick={() => setPendingConfirm(null)} disabled={pendingBusy}
                            className="px-3 py-1 text-sm border border-gray-300 text-gray-600 rounded hover:bg-white">
                            {t('common:buttons.cancel')}
                          </button>
                        </div>
                        {/* Rakendus ootab ka Meili sünki — pikal tööl peab olema näha, et midagi käib */}
                        {pendingBusy && (
                          <p className="mt-2 flex items-center gap-2 text-amber-900">
                            <Loader2 size={14} className="animate-spin shrink-0" />
                            {t('manage.reocr.pending.applying')}
                          </p>
                        )}
                      </div>
                    )}

                    {pendingConfirm === 'discard' && (
                      <div className="mt-2 border-t border-amber-200 pt-2 text-sm text-amber-900">
                        <p>{t('manage.reocr.pending.confirmDiscard', { count: applicable.filenames.length })}</p>
                        <div className="mt-2 flex items-center gap-2">
                          <button onClick={handleDiscardAll} disabled={pendingBusy}
                            className="px-3 py-1 text-sm bg-red-600 hover:bg-red-700 disabled:opacity-50 text-white rounded">
                            {pendingBusy ? <Loader2 size={13} className="animate-spin inline" /> : t('manage.reocr.pending.discardGo')}
                          </button>
                          <button onClick={() => setPendingConfirm(null)} disabled={pendingBusy}
                            className="px-3 py-1 text-sm border border-gray-300 text-gray-600 rounded hover:bg-white">
                            {t('common:buttons.cancel')}
                          </button>
                        </div>
                      </div>
                    )}

                    {pendingError && <p className="mt-2 text-sm text-red-700">{pendingError}</p>}
                  </div>
                )}

                {pendingResult && (
                  <div className="mx-4 mb-2 text-sm text-green-700">{pendingResult}</div>
                )}

                <div className="flex items-center gap-2 px-4 pt-2 text-sm text-gray-600">
                  <button
                    onClick={() => setGridCols((c) => Math.min(c + 1, MAX_COLS))}
                    disabled={gridCols >= MAX_COLS}
                    className="px-2 py-0.5 border rounded disabled:opacity-40"
                    title={t('thumbnails.smaller')}
                  >−</button>
                  <input
                    type="range"
                    min={MIN_COLS}
                    max={MAX_COLS}
                    value={MAX_COLS + MIN_COLS - gridCols}
                    onChange={(e) => setGridCols(MAX_COLS + MIN_COLS - Number(e.target.value))}
                    aria-label={t('thumbnails.columns')}
                  />
                  <button
                    onClick={() => setGridCols((c) => Math.max(c - 1, MIN_COLS))}
                    disabled={gridCols <= MIN_COLS}
                    className="px-2 py-0.5 border rounded disabled:opacity-40"
                    title={t('thumbnails.larger')}
                  >+</button>
                </div>
                <div
                  className="grid gap-3 p-4"
                  style={{ gridTemplateColumns: `repeat(${gridCols}, 1fr)` }}
                >
                  {visibleSorted.map((page) => {
                    const vNum = visibleNumByFile[page.filename];
                    const isFocused = focus != null && vNum === focus;
                    return (
                      <PageCard
                        key={page.filename}
                        ref={isFocused ? focusedCardRef : undefined}
                        isFocused={isFocused && highlightedNum === focus}
                        workId={workId!}
                        filename={page.filename}
                        imageName={page.lehekylje_pilt.split('/').pop() ?? ''}
                        visiblePageNum={vNum}
                        status={page.status}
                        hasText={page.has_text}
                        reocrState={mapReocrState(page.filename, reocrStatus)}
                        isSelected={selectedFiles.has(page.filename)}
                        isChanged={(draftPositions[page.filename] ?? page.page_num) !== page.page_num}
                        thumbCacheBust={thumbCacheBust}
                        imageToken={imageToken}
                        onToggle={handleToggle}
                        onEdit={() => setEditorTarget({ index: page.page_num - 1 })}
                        pendingOp={pendingOps[page.filename]}
                        splitX={splitX}
                        isHighlighted={highlightedFiles.has(page.filename)}
                        lineBoxState={lineBoxSummary?.pages[page.filename]?.state}
                      />
                    );
                  })}
                </div>
              </>
            )}

            {pageOpsResult && (
              <div className="mx-5 mb-2 mt-3 p-3 bg-green-50 border border-green-200 rounded text-sm text-green-800">
                {pageOpsResult}
              </div>
            )}

            {reorderError && (
              <div className="mx-5 mb-2 mt-3 p-3 bg-red-50 border border-red-200 rounded text-sm text-red-700">
                {reorderError}
              </div>
            )}


            {replaceSuccess && (
              <div className="mx-5 mb-4 p-3 bg-green-50 border border-green-200 rounded text-sm text-green-700">
                {replaceSuccess}
              </div>
            )}

            {replaceError && (
              <div className="mx-5 mb-4 p-3 bg-red-50 border border-red-200 rounded text-sm text-red-700">
                {replaceError}
              </div>
            )}

            {/* Lisa leht */}
            <div className="px-5 py-4 border-t border-gray-100">
              {/* PDF-töö olek on nähtav ka suletud vormiga: töö võib olla
                  üles võetud lehe värskenduse järel (resumeFollower). */}
              {pdfProgress && (
                <p className="text-sm text-gray-600 flex items-center gap-2 mb-2">
                  <Loader2 size={14} className="animate-spin" />
                  {t('manage.addPdf.progress', pdfProgress)}
                </p>
              )}
              {addPageResult && !showAddForm && (
                <p className="text-sm text-green-700 mb-2">{addPageResult}</p>
              )}
              {addPageError && !showAddForm && (
                <p className="text-sm text-red-600 mb-2">{addPageError}</p>
              )}
              {!showAddForm ? (
                <button
                  onClick={() => setShowAddForm(true)}
                  className="flex items-center gap-2 px-3 py-1.5 text-sm bg-primary-600 hover:bg-primary-700 text-white rounded transition-colors"
                >
                  <Plus size={15} />
                  {t('manage.addPage')}
                </button>
              ) : (
                <div className="bg-gray-50 border border-gray-200 rounded-lg p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-gray-700">{t('manage.addPageTitle')}</h3>

                  <div>
                    <label className="text-xs text-gray-500 block mb-1">{t('manage.addPageFile')}</label>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/jpeg,image/png,application/pdf"
                      multiple
                      disabled={addingPage}
                      onChange={(e) => {
                        const list = Array.from(e.target.files || []);
                        list.sort((a, b) => naturalCompare(a.name, b.name));
                        setAddFiles(list);
                        setShowAllNames(false);
                      }}
                      className="text-sm text-gray-700"
                    />
                    {addFiles.length > 1 && (
                      <p className="text-xs text-gray-500 mt-1">
                        {t('manage.addPagesFilesSelected', { count: addFiles.length })}
                      </p>
                    )}
                  </div>

                  <div>
                    <label className="text-xs text-gray-500 block mb-1">{t('manage.addPagePosition')}</label>
                    <select
                      value={addAfterPage}
                      onChange={(e) => setAddAfterPage(Number(e.target.value))}
                      disabled={addingPage}
                      className="text-sm border border-gray-300 rounded px-2 py-1 focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white"
                    >
                      <option value={0}>{t('manage.addPageToBeginning')}</option>
                      {pages.map((p) => (
                        <option key={p.page_num} value={p.page_num}>
                          {t('manage.addPageAfter', { num: p.page_num })}
                        </option>
                      ))}
                      <option value={-1}>{t('manage.addPageToEnd')}</option>
                    </select>
                  </div>

                  <ExemplarOriginSelect exemplars={exemplars} value={addOrigin} onChange={setAddOrigin} disabled={addingPage} />

                  {addFiles.length > 1 && (
                    <div className="text-xs text-gray-600">
                      <p className="font-medium mb-1">{t('manage.addPagesPreview')}</p>
                      <ol className="list-decimal list-inside space-y-0.5">
                        {(showAllNames || addFiles.length <= 15
                          ? addFiles
                          : [...addFiles.slice(0, 10), ...addFiles.slice(-5)]
                        ).map((f, i) => <li key={i} className="truncate">{f.name}</li>)}
                      </ol>
                      {addFiles.length > 15 && (
                        <button
                          type="button"
                          onClick={() => setShowAllNames((v) => !v)}
                          className="mt-1 text-primary-600 hover:underline"
                        >
                          {showAllNames
                            ? t('manage.addPagesShowLess')
                            : t('manage.addPagesShowAll', { count: addFiles.length })}
                        </button>
                      )}
                    </div>
                  )}

                  {addPageError && (
                    <p className="text-sm text-red-600">{addPageError}</p>
                  )}


                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={handleAddPage}
                      disabled={addFiles.length === 0 || addingPage || (exemplars.length > 0 && !addOrigin)}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-sm bg-primary-600 hover:bg-primary-700 disabled:opacity-40 text-white rounded transition-colors"
                    >
                      {addingPage ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}
                      {addFiles.length > 1
                        ? t('manage.addPagesSubmitMulti', { count: addFiles.length })
                        : t('manage.addPageSubmit')}
                    </button>
                    <button
                      onClick={() => { setShowAddForm(false); setAddFiles([]); setAddPageError(null); if (fileInputRef.current) fileInputRef.current.value = ''; }}
                      className="px-3 py-1.5 text-sm border border-gray-300 text-gray-600 rounded hover:bg-gray-50 transition-colors"
                    >
                      {t('common:buttons.cancel', 'Tühista')}
                    </button>
                    {uploadProgress && (
                      <div className="flex items-center gap-3 text-sm text-gray-600">
                        <span>{t('manage.addPagesProgress', uploadProgress)}</span>
                        <button
                          type="button"
                          onClick={() => { cancelRef.current = true; }}
                          className="text-red-600 hover:underline"
                        >
                          {t('manage.addPagesCancel')}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB: Prügikast */}
        {activeTab === 'trash' && (
          <>
          <div className="bg-white rounded-xl border border-gray-200 shadow-sm mb-6">
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
              <h2 className="font-semibold text-gray-800">{t('manage.tabTrash')}</h2>
              <button
                onClick={loadTrashPages}
                disabled={trashLoading}
                className="text-xs px-3 py-1 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 rounded text-gray-600 flex items-center gap-1"
              >
                {trashLoading ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
                {t('manage.trash.load')}
              </button>
            </div>

            {restoreMessage && (
              <div className={`mx-5 mt-4 p-3 rounded text-sm border ${
                restoreMessage.ok
                  ? 'bg-green-50 border-green-200 text-green-700'
                  : 'bg-red-50 border-red-200 text-red-700'
              }`}>
                {restoreMessage.text}
              </div>
            )}

            {trashError && (
              <div className="mx-5 mt-4 p-3 bg-red-50 border border-red-200 rounded text-sm text-red-700">
                {trashError}
              </div>
            )}

            {trashLoading && (
              <div className="flex items-center justify-center py-12 text-gray-400">
                <Loader2 size={24} className="animate-spin mr-2" />
                <span>{t('common:labels.loading')}</span>
              </div>
            )}

            {!trashLoaded && !trashLoading && !trashError && (
              <div className="p-5 text-center">
                <button
                  onClick={loadTrashPages}
                  className="px-4 py-2 text-sm bg-gray-100 hover:bg-gray-200 text-gray-700 rounded transition-colors"
                >
                  {t('manage.trash.load')}
                </button>
              </div>
            )}
          </div>

          {!trashLoading && trashLoaded && (() => {
            const { deleted, split } = ruhmita(trashPages);
            return (
              <>
                <TrashDeletedPages pages={deleted} workId={workId!} ticket={imageTicket}
                  restoringPage={restoringPage} onRestore={handleRestorePage} t={t} />
                <TrashModifiedImages images={modifiedImages} workId={workId!} ticket={imageTicket}
                  restoringOriginal={restoringOriginal} onRestoreOriginal={handleRestoreOriginal} t={t} />
                <TrashSplitRemnants pages={split} workId={workId!} ticket={imageTicket} t={t} />
              </>
            );
          })()}

          {/* Ohutsoon — prügikasti tabi all */}
          <div className="bg-white rounded-xl border border-red-200 shadow-sm">
          <div className="flex items-center gap-2 px-5 py-4 border-b border-red-100">
            <AlertTriangle size={16} className="text-red-500" />
            <h2 className="font-semibold text-red-800">{t('manage.dangerZone')}</h2>
          </div>
          <div className="p-5">
            {!deleteWorkConfirm ? (
              <button
                onClick={() => { setDeleteWorkConfirm(true); setDeleteWorkInput(''); }}
                className="px-3 py-1.5 text-sm border border-red-300 text-red-600 rounded hover:bg-red-50 transition-colors"
              >
                {t('management.deleteWork')}
              </button>
            ) : (
              <div className="bg-red-50 border border-red-200 rounded p-4 space-y-3">
                <p className="text-sm text-red-800">
                  {t('management.deleteWorkConfirmMessage', { title: workTitle || workId })}
                </p>
                <input
                  type="text"
                  value={deleteWorkInput}
                  onChange={(e) => setDeleteWorkInput(e.target.value)}
                  placeholder={t('management.deleteWorkInputPlaceholder', { word: t('management.deleteWorkConfirmWord') })}
                  className="w-full px-3 py-2 text-sm border border-red-200 rounded focus:outline-none focus:ring-2 focus:ring-red-500 bg-white"
                  autoFocus
                />
                {deleteWorkError && (
                  <p className="text-sm text-red-600 font-medium">{deleteWorkError}</p>
                )}
                <div className="flex gap-2">
                  <button
                    onClick={handleDeleteWork}
                    disabled={deletingWork || deleteWorkInput !== t('management.deleteWorkConfirmWord')}
                    className="px-3 py-1.5 text-sm bg-red-600 text-white rounded hover:bg-red-700 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                  >
                    {deletingWork ? <Loader2 size={14} className="animate-spin inline" /> : t('management.deleteWorkConfirm')}
                  </button>
                  <button
                    onClick={() => { setDeleteWorkConfirm(false); setDeleteWorkError(null); setDeleteWorkInput(''); }}
                    className="px-3 py-1.5 text-sm border border-gray-300 text-gray-600 rounded hover:bg-gray-50 transition-colors"
                  >
                    {t('management.deleteWorkCancel')}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
          </>
        )}

        {/* TAB: Asenda leheküljed */}
        {activeTab === 'replace' && (
          <div className="bg-white rounded-xl border border-gray-200 shadow-sm mb-6">
            <div className="flex items-center gap-2 px-5 py-4 border-b border-gray-100">
              <RefreshCw size={16} className="text-gray-500" />
              <h2 className="font-semibold text-gray-800">{t('manage.tabs.replace', 'Asenda leheküljed')}</h2>
            </div>
            <div className="p-5 space-y-4">
              <p className="text-sm text-gray-600">
                {t('manage.replaceHint')}
              </p>
              <div className="flex items-start gap-2 p-3 bg-amber-50 border border-amber-200 rounded-lg">
                <AlertTriangle size={15} className="text-amber-600 shrink-0 mt-0.5" />
                <p className="text-sm text-amber-800">
                  {t('manage.replaceWarning')}
                </p>
              </div>
              <button
                onClick={() =>
                  navigate(`/upload?replaceWorkId=${workId}&replaceWorkTitle=${encodeURIComponent(workTitle || workId || '')}`)
                }
                className="flex items-center gap-2 px-4 py-2 bg-primary-600 hover:bg-primary-700 text-white text-sm font-medium rounded-lg transition-colors"
              >
                <Upload size={15} />
                {t('manage.openUploadWizard')}
              </button>
            </div>
          </div>
        )}

      </div>

      {/* Lehe pildiredaktor (pööra/kärbi + poolita) */}
      {editorTarget && (
        <PageImageEditorModal
          workId={workId!}
          pages={pages.map(p => ({ filename: p.lehekylje_pilt.split('/').pop() ?? '', page_num: p.page_num }))}
          initialIndex={editorTarget.index}
          imageToken={imageToken}
          onClose={() => setEditorTarget(null)}
          onPagesChanged={async () => {
            const fresh = await loadPages();
            markImagesChanged();
            return fresh;
          }}
          onReplaceImage={handleReplaceImage}
          exemplars={exemplars}
          cacheBust={thumbCacheBust}
          pendingOps={pendingOps}
          globalSplitX={splitX}
          onSplitChange={handleEditorSplitChange}
          onEditChange={handleEditorEditChange}
          onAdjustClear={handleEditorAdjustClear}
          // Järjekorra mustandi ajal on lehetoimingud blokeeritud (ADR 0050) — siis teed ei pakuta.
          onApplyAll={hasReorderChanges || pageOpsSaving ? undefined : () => { setEditorTarget(null); setPageOpsConfirmOpen(true); }}
        />
      )}

      {/* Reakastide ülevaatus (#897): sama URL hashimiseks ja <img src>-iks. */}
      {lineBoxReviewOpen && workId && lineBoxSummary && (
        <LineBoxReviewModal
          workId={workId}
          files={[...pages].sort((a, b) => a.page_num - b.page_num)
            .map((p) => p.filename)
            .filter((f) => (lineBoxSummary.pages[f]?.state ?? 'missing') !== 'missing')}
          states={Object.fromEntries(Object.entries(lineBoxSummary.pages).map(([f, v]) => [f, v.state]))}
          imageUrlOf={(f) => {
            const img = pages.find((p) => p.filename === f)?.lehekylje_pilt.split('/').pop() ?? f;
            // `v` = sama pildiepohh mis pisipiltidel/pildiredaktoril: pärast pööret/kärbet
            // samas sessioonis saavad <img> ja räsi päring SAMA värske URL-i.
            const token = imageToken ? `&exp=${imageToken.exp}&sig=${imageToken.sig}` : '';
            return `${IMAGE_BASE_URL}/${workId}/${img}?v=${thumbCacheBust}${token}`;
          }}
          onClose={() => setLineBoxReviewOpen(false)}
          onReviewed={(f, state) => setLineBoxSummary((s) => s && s.pages[f]
            ? { ...s, pages: { ...s.pages, [f]: { ...s.pages[f], state } } } : s)}
        />
      )}

      {/* Hõljuv alumine kontekstiriba (valik + järjekorra tegevused) */}
      {activeTab === 'pages' && (
        <PageActionBar
          selectedCount={selectedFiles.size}
          onClearSelection={handleClearSelection}
          moveTarget={moveTarget}
          setMoveTarget={setMoveTarget}
          moveCanApply={pageOpsCount === 0 && moveTarget.trim() !== '' && !!(moveResult && moveResult.ok)}
          moveHintText={moveHintText}
          onMove={handleMove}
          actionsDisabled={hasReorderChanges || pageOpsCount > 0}
          actionsDisabledTitle={pageOpsCount > 0 ? t('manage.pageOps.blocked') : t('manage.bulkDelete.draftBlocked')}
          onReocrClick={() => { setBatchProvider('loss'); setBatchConfirm(true); }}
          onGeminiReocrClick={() => { setBatchProvider('gemini'); setBatchConfirm(true); }}
          geminiEnabled={geminiEnabled}
          batchProvider={batchProvider}
          batchConfirm={batchConfirm}
          selectedWithTextCount={selectedWithTextCount}
          onBatchGo={handleBatchReocr}
          onBatchCancel={() => setBatchConfirm(false)}
          batchError={batchError}
          onDeleteClick={() => setBulkDeleteConfirm(true)}
          bulkDeleteConfirm={bulkDeleteConfirm}
          bulkDeleting={bulkDeleting}
          onBulkDeleteGo={handleBulkDelete}
          onBulkDeleteCancel={() => setBulkDeleteConfirm(false)}
          bulkDeleteError={bulkDeleteError}
          hasReorderChanges={hasReorderChanges}
          changedCount={changedCount}
          reorderSaving={reorderSaving}
          onReorderSave={handleReorderSave}
          onDiscardReorder={handleDiscardReorder}
          pageOpsCount={pageOpsCount}
          pageOpsDisabled={hasReorderChanges || pageOpsSaving}
          onSplitSelected={() => setPendingOps((o) => setPendingSplit(o, selectedFiles, true))}
          onNoSplitSelected={() => setPendingOps((o) => setPendingSplit(o, selectedFiles, false))}
          onRotateSelected={(delta) => setPendingOps((o) => rotatePending(o, selectedFiles, delta))}
          splitPercent={splitPercent}
          setSplitPercent={setSplitPercent}
          pageOpsSaving={pageOpsSaving}
          pageOpsProgress={pageOpsProgress}
          pageOpsError={pageOpsError}
          onApplyPageOps={() => setPageOpsConfirmOpen(true)}
          onDiscardPageOps={() => { setPendingOps({}); setPageOpsError(null); }}
        />
      )}

      <ConfirmModal
        isOpen={discardConfirmOpen}
        title={t('manage.reorder.discardTitle')}
        message={t('manage.reorder.discardConfirm')}
        onConfirm={applyDiscardReorder}
        onCancel={() => setDiscardConfirmOpen(false)}
        variant="danger"
      />

      <ConfirmModal
        isOpen={reorderConfirmOpen}
        title={t('manage.reorderConfirmTitle')}
        message={t('manage.reorderConfirm')}
        onConfirm={() => { void saveReorder(); }}
        onCancel={() => setReorderConfirmOpen(false)}
      />

      <ConfirmModal
        isOpen={pageOpsConfirmOpen}
        title={t('manage.pageOps.confirmTitle')}
        message={t('manage.pageOps.confirm', { count: pageOpsCount })}
        onConfirm={() => { void savePageOps(); }}
        onCancel={() => setPageOpsConfirmOpen(false)}
      />

      <UnsavedChangesDialog {...dialogProps} />
    </div>
  );
};

export default WorkManage;
