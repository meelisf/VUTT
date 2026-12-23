import React, { useEffect, useMemo, useState, useCallback, useRef } from 'react';
import { isAtLeast, canEditWork } from '../utils/roleUtils';
import { useTranslation } from 'react-i18next';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { MeiliSearch } from 'meilisearch';
import { useUnsavedChangesGuard } from '../hooks/useUnsavedChangesGuard';
import { useAdjacentPagePrefetch } from '../hooks/useAdjacentPagePrefetch';
import { getPage, savePage, type ProposalRef } from '../services/pageService';
import type { PageFields, SaveOutcome } from '../components/editor/pageConflict';
import { getWorkMetadata, getWorkPageImages } from '../services/workService';
import type { Page, Work } from '../types';
import { PageStatus } from '../types';
import ImageViewer from '../components/ImageViewer';
import ThumbnailGrid from '../components/ThumbnailGrid';
import TextEditor from '../components/TextEditor';
import UnsavedChangesDialog from '../components/UnsavedChangesDialog';
import LanguageSwitcher from '../components/LanguageSwitcher';
import { useUser } from '../contexts/UserContext';
import { useNotify } from '../contexts/FeedbackContext';
import { imageFileFromUrl } from '../utils/imageFileFromUrl';
import { useImageToken, withImageToken } from '../contexts/ImageTokenContext';
import { getWorkImageEpoch, withWorkImageEpoch } from '../utils/workImageEpoch';
import { getViewerToken, type ViewerTokenResponse } from '../services/workApi';
import { ApiError, apiPost } from '../services/apiClient';
import { useCollection } from '../contexts/CollectionContext';
import { getWorkSetWorkIds } from '../services/workSetService';
import { collectionForWorkSearch } from '../utils/workSearchSelection';
import { useMeiliIndex } from '../contexts/MeilisearchContext';
import { createLatestRequest, needsPageLoad, pageLoadKey } from './workspacePageLoad';
import MetadataModal from '../components/MetadataModal';
import { ChevronLeft, ChevronRight, AlertTriangle, Search, LogIn, Copy, Check, LayoutGrid } from 'lucide-react';
import UserMenu from '../components/UserMenu';
import WorkspaceBackButton from '../components/editor/WorkspaceBackButton';
import TaskStrip, { useActiveTask } from '../components/tasks/TaskStrip';
import WorkspaceMobileView from '../components/mobile/WorkspaceMobileView';
import LoginModal from '../components/LoginModal';
import { getLabel } from '../utils/metadataUtils';
import { ErrorBanner } from '../components/ErrorBanner';
import { FILE_API_URL, MEILI_HOST, MEILI_INDEX } from '../config';
import { buildManageLink } from '../utils/manageDeeplink';

const Workspace: React.FC = () => {
  const { t } = useTranslation(['workspace', 'common', 'auth']);
  const notify = useNotify();
  const { user, authToken, logout, sessionExpired, clearSessionExpired, isLoading: authInitializing } = useUser();
  const isAdmin = isAtLeast(user?.role, 'admin');
  const { collections, selection, setSelectedCollection } = useCollection();
  const index = useMeiliIndex();
  const [viewerToken, setViewerToken] = useState<string | null>(null);
  const effectiveIndex = useMemo(() => {
    if (viewerToken) return new MeiliSearch({ host: MEILI_HOST, apiKey: viewerToken }).index(MEILI_INDEX);
    return index;
  }, [index, viewerToken]);
  const { workId, pageNum } = useParams<{ workId: string, pageNum: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const activeTask = useActiveTask(workId); // enne varajasi return'e: püsib lehevahetusel
  const [loading, setLoading] = useState(true);
  // Lehe laadimine sama teose sees — ei võta editorit maha, näitab ainult riba.
  const [pageLoading, setPageLoading] = useState(false);
  // Viimati laetud teos. Eristab "teose vahetus" (spinner) ja "lehe vahetus
  // samas teoses" (raam jääb püsima).
  const loadedWorkIdRef = useRef<string | null>(null);
  // Viimati edukalt laetud leht (`pageLoadKey`). Sama võtmega effecti kordus —
  // Meili tokeni uuendus, sessiooni olek, uuesti sisselogimine — lehte EI lae:
  // see kirjutaks redaktori salvestamata teksti üle (vt workspacePageLoad.ts).
  const loadedPageKeyRef = useRef<string | null>(null);
  // Hilinenud vastus (eelmise lehe päring) ei tohi uut lehte üle kirjutada.
  const latestPageRequestRef = useRef(createLatestRequest());
  const [error, setError] = useState<string | null>(null);
  const [errorRequiresLogin, setErrorRequiresLogin] = useState(false);
  const [page, setPage] = useState<Page | null>(null);
  const [work, setWork] = useState<Work | undefined>(undefined);
  const [editorChanges, setEditorChanges] = useState(false);
  const [copied, setCopied] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const handleCopyPermalink = () => {
    if (!workId) return;
    const permalinkUrl = `${window.location.origin}/work/${workId}`;
    navigator.clipboard.writeText(permalinkUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const [currentStatus, setCurrentStatus] = useState<PageStatus | null>(null);
  const statusDirty = page && currentStatus ? currentStatus !== page.status : false;
  const hasUnsavedChanges = editorChanges || statusDirty;

  // Sünkroniseeri olekud kui leht vahetub
  useEffect(() => {
    setEditorChanges(false);
  }, [pageNum]);

  // Upload-viisardilt tulnud hoiatused (nt import õnnestus, aga Git commit mitte)
  // kuvatakse tööle jõudes ühekordselt ja eemaldatakse history state'ist.
  useEffect(() => {
    const uploadWarning = (location.state as { uploadWarning?: string } | null)?.uploadWarning;
    if (!uploadWarning) return;
    setSaveError(uploadWarning);
    navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
  }, [location.pathname, location.search, location.state, navigate]);

  // Metaandmete muutmise modal
  const [isMetaModalOpen, setIsMetaModalOpen] = useState(false);

  // Redaktori salvestus dialoogi jaoks (flush-variant, vt handleGuardSave)
  const editorSaveRef = useRef<(() => Promise<boolean>) | null>(null);

  // Login modaali olek
  const [showLoginModal, setShowLoginModal] = useState(false);

  // Thumbnail grid-vaate olek
  const [isGridView, setIsGridView] = useState(false);
  const [gridPages, setGridPages] = useState<{ pageNum: number; imageUrl: string; hasAnnotations: boolean }[]>([]);
  const [gridLoading, setGridLoading] = useState(false);
  const [gridCols, setGridCols] = useState(5); // min 3, max 10 (vt ThumbnailGrid)

  // Ruudustikust valitud lehenumber: see üks vahetus tehakse ilma skaneeringu
  // fade'ita (vt ImageViewer prop `skipFade`). Hoiame numbrit, mitte lippu —
  // nii ei jää fade-vaba olek kehtima, kui vahepeal mujale liigutakse. Muud
  // navigeerimisteed nullivad selle selgesõnaliselt.
  const [gridSelectedPage, setGridSelectedPage] = useState<number | null>(null);

  const currentPageNum = parseInt(pageNum || '1', 10);

  // Lehekülje numbri sisestamise olek
  const [inputPage, setInputPage] = useState(pageNum || '1');

  // Sünkroniseeri sisendväli URL-i muutustega (nt nuppudega navigeerimisel)
  useEffect(() => {
    setInputPage(pageNum || '1');
  }, [pageNum]);

  // Pildi HMAC-allkiri — üks kord teose kohta (ühine vahemälu, #673).
  // Vajalik piiratud kollektsioonide piltidele, kuna image server on eraldi server
  // ja auth credentials-eid ei saa <img src> päringuga kaasa saata. Anonüümselt
  // ainult jagatud teosele (viewer-token on siis olemas). `refresh` EI OLE sees:
  // uus allkiri muudaks suure pildi src-i ja laeks selle keset tööd uuesti.
  const imageToken = useImageToken(workId, { enabled: !!authToken || !!viewerToken });

  // Salvestus dialoogi jaoks: flush-variant, mis liidab ka kommentaari-mustandi.
  // Tagastab `false`, kui salvestamine ebaõnnestus — dialoog jääb siis avatuks.
  //
  // Registreerimata ref (redaktorit pole monteeritud) tagastab `true`: siis ei ole
  // ka midagi salvestada ja kasutajat ei tohi dialoogi lõksu jätta.
  const handleGuardSave = useCallback(async (): Promise<boolean> => {
    if (!editorSaveRef.current) return true;
    return editorSaveRef.current();
  }, []);

  const { dialogProps, runGuarded, allowNextNavigation } = useUnsavedChangesGuard({
    isDirty: hasUnsavedChanges,
    onSave: handleGuardSave,
  });

  const handlePageInputSubmit = () => {
    if (!workId) return;
    setGridSelectedPage(null);
    const newPage = parseInt(inputPage, 10);
    const totalPages = work?.page_count || 0;

    // Kontrollime, et number oleks valiidne ja piires (kui lehekülgede arv on teada)
    if (!isNaN(newPage) && newPage >= 1 && (totalPages === 0 || newPage <= totalPages)) {
      if (newPage !== currentPageNum) {
        runGuarded(() => navigate(`/work/${workId}/${newPage}`, { replace: true }));
      }
    } else {
      // Taasta praegune number, kui sisestus oli vigane
      setInputPage(currentPageNum.toString());
    }
  };

  useEffect(() => {
    if (!effectiveIndex) return;
    // Värske tab (nt Review-lingist, järjehoidjast, refreshist): auth initsialiseerub
    // async (initAuth → /verify-token + Meili-tokeni värskendus). Kuni see käib, oota —
    // muidu läheks restricted-teose päring anonüümse Meili-tokeniga → 403 → vale "logi
    // sisse" vilkumine. `loading` jääb true (spinner). Effect jookseb uuesti kui
    // authInitializing → false (dep-listis).
    if (authInitializing) return;
    if (workId && !needsPageLoad(loadedPageKeyRef.current, pageLoadKey(workId, currentPageNum, viewerToken))) {
      // Tagasi juba laetud lehele, kuni teise lehe päring veel käib: see päring
      // tühistatakse, muidu kirjutaks tema vastus kuvatud lehe üle.
      latestPageRequestRef.current.invalidate();
      setPageLoading(false);
      return;
    }
    const requestId = latestPageRequestRef.current.begin();
    const isStale = () => !latestPageRequestRef.current.isCurrent(requestId);
    const loadData = async () => {
      if (!workId) {
        setError(t('errors.workIdMissing'));
        setLoading(false);
        return;
      }
      // Spinner ainult teose vahetusel või esmalaadimisel. Sama teose sees lehte
      // vahetades jääb raam püsima — TextEditor sünkroniseerib sisu ise
      // (useEditorState `page`-effect), muidu monteeriks CodeMirror end iga
      // pöörde peal maha ja uuesti.
      const isWorkSwitch = loadedWorkIdRef.current !== workId;
      if (isWorkSwitch) setLoading(true);
      setPageLoading(true);
      setError(null);
      setErrorRequiresLogin(false);
      try {
        const pageData = await getPage(effectiveIndex, workId, currentPageNum);
        if (isStale()) return;

        // Shareable fallback: teos on piiratud kollektsioonis aga võib olla jagatud.
        // Saadame ka Authorization päise — kui Meili indeks on (veel/taas) anonüümses
        // olekus (init-võidujooks või tokeni-värskenduse degradatsioon), siis getPage
        // tagastab piiratud teose puhul null. Auth päisega saab autenditud admin/editor
        // siiski teose-skoobiga tokeni ja leht laeb; ilma selleta tuli "Ligipääs keelatud".
        if (!pageData && !viewerToken) {
          let data: ViewerTokenResponse | null = null;
          let status = 0;
          try {
            data = await getViewerToken(workId, authToken);
          } catch (err) {
            // Võrgutõrge läheb välimisse catch'i; HTTP-vastus jääb siin otsustada.
            if (!(err instanceof ApiError)) throw err;
            status = err.status;
          }
          if (isStale()) return;
          if (data?.token) {
            setViewerToken(data.token);
            return; // effectiveIndex uuendub → useEffect käivitub uuesti
          } else if (status === 403) {
            if (sessionExpired) {
              setError(t('errors.sessionExpiredProtectedWork'));
              setErrorRequiresLogin(true);
              setShowLoginModal(true);
            } else if (!user) {
              setError(t('errors.loginRequiredProtectedWork'));
              setErrorRequiresLogin(true);
            } else {
              setError(t('errors.accessDenied', { defaultValue: "Ligipääs keelatud." }));
            }
            setLoading(false);
            return;
          }
        }

        if (!pageData) {
          loadedPageKeyRef.current = null;
          setError(t('errors.pageNotFound', { defaultValue: "Lehekülge ei leitud. Võimalik, et dokumendi lehekülgi on vahepeal ümber tõstetud või kustutatud. Proovi minna teose avalehele." }));
        } else {
          setPage(pageData);
          setCurrentStatus(pageData.status);
          loadedWorkIdRef.current = workId;
          loadedPageKeyRef.current = pageLoadKey(workId, pageData.page_number, viewerToken);
          // Redirect logic: If we asked for page 1, but got page 5 (because book starts there),
          // update the URL to reflect reality.
          if (pageData.page_number !== currentPageNum) {
            navigate(`/work/${workId}/${pageData.page_number}`, { replace: true });
          }
        }
      } catch (e: any) {
        if (isStale()) return;
        loadedPageKeyRef.current = null;
        console.error("Failed to load page", e);
        setError(e.message || t('errors.loadFailed'));
      } finally {
        // Aegunud päring ei puutu laadimisolekut — uus päring haldab seda ise.
        if (!isStale()) {
          setLoading(false);
          setPageLoading(false);
        }
      }
    };
    loadData();
  }, [effectiveIndex, workId, currentPageNum, navigate, viewerToken, authToken, sessionExpired, user, authInitializing, t]);

  // Teose metaandmed — sõltuvad ainult teosest, mitte lehenumbrist. Eraldi
  // effect, et lehe vahetus samas teoses ei tooks kaasa uut Meili päringut ega
  // /get-work-metadata edasi-tagasi-käiku (#185). `effectiveIndex` on deps-listis,
  // sest piiratud teose puhul saab metaandmed kätte alles viewer-tokeniga.
  useEffect(() => {
    if (!effectiveIndex) return;
    if (authInitializing) return;
    if (!workId) return;
    let cancelled = false;

    // Teost vahetades ei tohi eelmise teose metaandmed hetkeks alles jääda —
    // lehe effect võib lõpetada enne seda ja renderdaks vale pealkirja/lehearvu.
    setWork(prev => (prev && prev.work_id !== workId ? undefined : prev));

    const loadWork = async () => {
      try {
        const workData = await getWorkMetadata(effectiveIndex, workId);
        if (cancelled || !workData) return;
        setWork(workData);

        // `shareable` on autoriteetne ainult failisüsteemist — Meili väärtus võib
        // olla vananenud. Endpoint nõuab editor-rolli, seega ülejäänutel jääb
        // kehtima Meili väärtus. Ei blokeeri lehe renderdust.
        if (!authToken) return;
        // original_path on endpointis ainult varuvariant (work_id on esmane) ja
        // pärineb samast Meili väljast mis lehe oma (originaal_kataloog).
        const metaData = await apiPost<any>(`${FILE_API_URL}/get-work-metadata`,
          { work_id: workId, original_path: workData.catalog_name }, { token: authToken });
        if (cancelled) return;
        if (metaData?.status === 'success' && metaData.metadata && typeof metaData.metadata.shareable === 'boolean') {
          const { shareable } = metaData.metadata;
          setWork(prev => (prev ? { ...prev, shareable } : prev));
        }
      } catch { /* Meili väärtus jääb fallbackiks */ }
    };

    loadWork();
    return () => { cancelled = true; };
  }, [effectiveIndex, workId, authToken, authInitializing]);

  // Metaandmete modaali avamine
  const openMetaModal = () => {
    if (page) setIsMetaModalOpen(true);
  };

  // Metaandmete salvestamise callback
  const handleMetadataSaved = (updatedPage: Partial<Page>, updatedWork: Partial<Work>) => {
    if (page) {
      setPage({ ...page, ...updatedPage });
    }
    if (work) {
      setWork({ ...work, ...updatedWork });
    }
  };

  const handleSave = async (updatedPage: Page, base: PageFields, proposal?: ProposalRef): Promise<SaveOutcome> => {
    // Kontrolli, kas kasutaja on sisse logitud
    if (!user) {
      setSaveError(t('saveError.notLoggedIn'));
      throw new Error(t('saveError.notLoggedIn'));
    }
    // Kontrolli autentimistõendit
    if (!authToken) {
      setSaveError(t('saveError.tokenMissing'));
      throw new Error(t('saveError.tokenMissing'));
    }


    // Toimetaja/admin muudatused salvestatakse otse
    const pageWithStatus = { ...updatedPage, status: currentStatus || updatedPage.status };
    // Staatust omab Workspace (`currentStatus`), mitte redaktor: baasi staatus
    // on viimati laaditud/salvestatud `page.status` (#455).
    const baseWithStatus = { ...base, status: page?.status ?? base.status };
    try {
      const { page: savedPage, merged, gitWarning } = await savePage(
        pageWithStatus, t('history.action.saved_changes'), user.name, authToken, baseWithStatus, proposal,
      );
      setPage(savedPage);
      setCurrentStatus(savedPage.status);
      // Salvestamata oleku otsustab AINULT redaktor (`onUnsavedChanges`, D11-04):
      // siin nullimine kustutaks hoiatuse ka siis, kui salvestuse ajal trükiti edasi.
      // Sisu on kettal, ajalookirje puudub — nagu metaandmete salvestusel (D11-08).
      if (gitWarning) notify(t('common:error.gitCommitFailed'), 'warning');
      return { merged };
    } catch (e: any) {
      if (e.message === 'AUTH_EXPIRED' || e.status === 401) {
        // Token aegunud salvestamise ajal — ava LoginModal
        logout();
        setShowLoginModal(true);
      }
      // Viga edasi redaktorile: muidu märgiks `runSave` ebaõnnestunud
      // salvestuse salvestatuks (isDirty → false) ja muudatus kaoks vaikselt.
      throw e;
    }
  };

  // Halduses muudetud pildid (kärbe/pööre/poolitus/asendus) saavad uue URL-i —
  // muidu annab brauser sama dokumendi piires vana pildi mälust (workImageEpoch.ts).
  // Workspace monteerub halduselt naastes uuesti, seega piisab lugemisest teose kaupa.
  const imageEpoch = useMemo(() => getWorkImageEpoch(workId), [workId]);

  const appendImageToken = useCallback((url: string): string => {
    return withImageToken(withWorkImageEpoch(url, imageEpoch), imageToken);
  }, [imageToken, imageEpoch]);

  const currentImageSrc = useMemo(() => {
    if (!page?.image_url) return '';
    return appendImageToken(page.image_url);
  }, [appendImageToken, page?.image_url]);

  // Kõrvallehtede skaneeringute eellaadimine (#186) — peab olema pärast
  // appendImageToken'i definitsiooni.
  useAdjacentPagePrefetch({
    index: effectiveIndex,
    workId,
    currentPageNum,
    pageCount: work?.page_count,
    appendImageToken,
    enabled: !loading && !error && !!page,
  });

  const handleOpenGridView = useCallback(async () => {
    if (!work || !effectiveIndex) return;
    setIsGridView(true);
    setGridLoading(true);
    const pages = await getWorkPageImages(effectiveIndex, work.work_id, work.page_count);
    // Alati läbi appendImageToken'i: ka allkirjata (avalik teos) vajab `?v=` epochi,
    // muidu näitab ruudustik pärast halduses kärpimist vana pisipilti (N19-18).
    setGridPages(pages.map(p => ({ ...p, imageUrl: appendImageToken(p.imageUrl) })));
    setGridLoading(false);
  }, [work, effectiveIndex, appendImageToken]);

  const handleSelectFromGrid = useCallback((pageNum: number) => {
    setIsGridView(false);
    setGridSelectedPage(pageNum);
    runGuarded(() => navigate(`/work/${workId}/${pageNum}`, { replace: true }));
  }, [runGuarded, navigate, workId]);

  const navigatePage = useCallback((delta: number) => {
    if (!workId) return;

    // Noolega lappamine on just see juhtum, mille jaoks fade tehti.
    setGridSelectedPage(null);

    const newPage = currentPageNum + delta;

    // Validate bounds
    if (newPage < 1) return;
    if (work?.page_count && newPage > work.page_count) return;

    // ?q= jäetakse URL-ist välja — eesmärk: otsisõna paneel avaneb ainult esimesel lehel, mitte iga lehevahetusel
    runGuarded(() => navigate(`/work/${workId}/${newPage}`, { replace: true }));
  }, [workId, currentPageNum, work?.page_count, runGuarded, navigate]);

  if (loading) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-gray-50">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600 mx-auto mb-4"></div>
          <p className="text-gray-500 font-medium">{t('common:labels.loading')}</p>
        </div>
      </div>
    );
  }

  // Login modaal jagatud nii vea- kui tavavaate vahel. Vearee varajane return
  // (allpool) jättis modaali muidu monteerimata → "logi sisse" nupp ei avanud
  // midagi (väljalogitud kasutaja piiratud teosel).
  const loginModal = (
    <LoginModal
      isOpen={showLoginModal}
      onClose={() => {
        setShowLoginModal(false);
        clearSessionExpired();
      }}
      message={sessionExpired ? t('errors.sessionExpiredProtectedWork') : undefined}
    />
  );

  if (error || !page) {
    return (
      <>
      <div className="h-screen w-screen flex items-center justify-center bg-gray-50">
        <div className="text-center max-w-md p-8 bg-white rounded-lg shadow-sm border border-gray-200">
          <div className={`mb-4 flex justify-center ${errorRequiresLogin ? 'text-primary-500' : 'text-red-500'}`}>
            {errorRequiresLogin ? <LogIn size={48} /> : <AlertTriangle size={48} />}
          </div>
          <h2 className="text-xl font-bold text-gray-800 mb-2">
            {errorRequiresLogin ? t('common:errors.loginRequiredTitle') : t('common:errors.unknownError')}
          </h2>
          <p className="text-gray-600 mb-6">{error || t('common:errors.unknownError')}</p>
          <div className="text-xs bg-gray-100 p-2 rounded mb-4 text-left font-mono overflow-auto max-h-32">
            Debug: WorkID: {workId}, Page: {currentPageNum}
          </div>
          <div className="flex gap-3 justify-center">
            {errorRequiresLogin ? (
              <button
                onClick={() => setShowLoginModal(true)}
                className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded hover:bg-primary-700 transition-colors"
              >
                <LogIn size={16} />
                {t('auth:login.title')}
              </button>
            ) : (
              <button
                onClick={() => navigate(`/work/${workId}/1`, { replace: true })}
                className="px-4 py-2 bg-primary-600 text-white rounded hover:bg-primary-700 transition-colors"
              >
                {t('workspace:navigation.toFirstPage', 'Mine teose algusesse')}
              </button>
            )}
            <button
              onClick={() => navigate('/')}
              className="px-4 py-2 bg-gray-200 text-gray-700 rounded hover:bg-gray-300 transition-colors"
            >
              {t('navigation.backToDashboard')}
            </button>
          </div>
        </div>
      </div>
      {loginModal}
      </>
    );
  }

  // Navigeerimine tagasi dashboardile või otsingusse (salvestatud URL-i järgi)
  const getReturnUrl = () => sessionStorage.getItem('vutt_return_url') || '/';
  const handleNavigateBack = () => {
    const returnUrl = getReturnUrl();
    runGuarded(() => navigate(returnUrl));
  };

  // Navigeerimine otsingusse (selle teose piires)
  const handleNavigateToSearch = async () => {
    const workCollections = work?.collections_hierarchy ?? work?.collections ?? [];
    // Valik, mis teost juba sisaldab, jääb — ka töökollektsioon (vt collectionForWorkSearch).
    let workSetIds: string[] | null = null;
    if (selection.kind === 'work_set') {
      workSetIds = await getWorkSetWorkIds(selection.id).catch(() => null);
    }
    const switchTo = collectionForWorkSearch(selection, workCollections, workId ?? '', workSetIds);
    if (switchTo) setSelectedCollection(switchTo);
    runGuarded(() => navigate(`/search?work=${workId}`));
  };

  // COinS (ContextObjects in Spans) Zotero jaoks
  const generateCoins = () => {
    if (!page) return null;

    const title = work?.title || page.title || '';

    // Leia autor ja respondens creators massiivist
    let author = page.autor || '';
    let respondens = page.respondens || '';

    if (work?.creators && work.creators.length > 0) {
      const authorCreator = work.creators.find(c => c.role === 'praeses' || c.role === 'auctor');
      if (authorCreator) author = authorCreator.name;

      const respondensCreator = work.creators.find(c => c.role === 'respondens');
      if (respondensCreator) respondens = respondensCreator.name;
    }

    const year = work?.year ?? page.year ?? 0;
    const place = getLabel(work?.location || page.location || '');
    const printer = getLabel(work?.publisher || page.publisher || '');
    const languages = work?.languages || page.languages || [];

    const params = new URLSearchParams();
    params.set('ctx_ver', 'Z39.88-2004');
    params.set('rft_val_fmt', 'info:ofi/fmt:kev:mtx:book');
    params.set('rft.genre', 'book');
    if (title) params.set('rft.btitle', title);
    if (author) params.set('rft.au', author);
    if (respondens) params.set('rft.contributor', respondens); // Respondens kui kaastööline
    if (year) params.set('rft.date', year.toString());
    if (place) params.set('rft.place', place);
    if (printer) params.set('rft.pub', printer);
    if (languages.length > 0) params.set('rft.language', languages.join(', '));
    const extUrl = work?.external_url || page.external_url;
    if (extUrl && /^https?:\/\//.test(extUrl)) params.set('rft_id', extUrl);

    return params.toString();
  };

  return (
    <div className="workspace-container h-screen flex flex-col bg-gray-100 overflow-hidden">
      <TaskStrip id={activeTask.id} onClose={activeTask.dismiss} />
      {/* COinS for Zotero - peidetud span bibliograafiliste andmetega */}
      {page && <span className="Z3988" title={generateCoins() || ''} />}

      {/* Lehe vahetus samas teoses ei võta editorit maha (vt loadData) — õhuke
          riba annab tagasiside, ilma et raam vahepeal kaoks. */}
      {pageLoading && (
        <div
          className="fixed top-0 left-0 right-0 h-0.5 bg-primary-500/70 animate-pulse z-[60]"
          role="status"
          aria-label={t('common:labels.loading')}
        />
      )}

      {/* Top Navigation Bar (desktop only) */}
      {/* Kolm veergu (võrdsed külgveerud): lehenavigeerimine püsib keskel ka siis, kui
          vasakule lisandub tagasinupp (#587) — `justify-between` lükkas ta paremale. */}
      <div className="hidden md:grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] gap-4 h-12 bg-white border-b border-gray-200 items-center px-4 shrink-0 shadow-sm relative z-50">
        <div className="flex items-center gap-2 min-w-0 overflow-hidden">
          {/* Avaleht */}
          <button
            onClick={handleNavigateBack}
            className="p-1.5 hover:bg-gray-100 rounded-md text-gray-600 transition-colors flex items-center gap-1.5"
            title={t('navigation.backToDashboard')}
          >
            <img src="/logo.png" alt="VUTT" className="h-5 w-auto" />
            <span className="font-bold text-gray-800 tracking-tight hidden sm:inline">{t('common:app.name')}</span>
          </button>
          {/* Tagasi nimekirja / otsingusse — ainult siis, kui sealt tuldi (#587) */}
          <WorkspaceBackButton returnUrl={sessionStorage.getItem('vutt_return_url')} onBack={handleNavigateBack} />
          {/* Otsing */}
          <button
            onClick={handleNavigateToSearch}
            className="p-1.5 hover:bg-primary-50 rounded-md text-primary-600 transition-colors flex items-center gap-1.5 text-sm"
            title={t('common:buttons.search')}
          >
            <Search size={16} />
            <span className="hidden sm:inline">{t('common:buttons.search')}</span>
          </button>
          <div className="h-6 w-px bg-gray-300"></div>
          <div className="flex items-center gap-1 text-sm">
            <span className="text-gray-500">ID:</span>
            <button
              onClick={handleCopyPermalink}
              className="group flex items-center gap-1.5 font-mono text-gray-700 bg-gray-100 hover:bg-gray-200 px-1.5 py-0.5 rounded text-xs transition-colors"
              title={t('workspace:navigation.copyPermalink', 'Kopeeri permalink (vutt:ID)')}
            >
              {workId}
              {copied ? (
                <Check size={12} className="text-green-600" />
              ) : (
                <Copy size={12} className="text-gray-400 group-hover:text-gray-600" />
              )}
            </button>
          </div>
        </div>

        {/* Pagination Controls */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => navigatePage(-1)}
            disabled={currentPageNum <= 1}
            className="p-1.5 hover:bg-gray-100 rounded text-gray-600 disabled:opacity-30 transition-all"
          >
            <ChevronLeft size={20} />
          </button>
          <div className="flex items-center gap-1.5 mx-1">
            <span className="text-sm font-medium text-gray-600">{t('navigation.page')}</span>
            <input
              className="w-12 text-center text-sm font-medium border border-gray-300 rounded px-1 py-0.5 focus:ring-2 focus:ring-primary-500 outline-none text-gray-700"
              value={inputPage}
              onChange={(e) => setInputPage(e.target.value)}
              onBlur={handlePageInputSubmit}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  handlePageInputSubmit();
                  e.currentTarget.blur();
                }
              }}
            />
            {work?.page_count && (
              <span className="text-sm font-medium text-gray-500 select-none">
                / {work.page_count}
              </span>
            )}
          </div>
          <button
            onClick={() => navigatePage(1)}
            disabled={work?.page_count ? currentPageNum >= work.page_count : false}
            className="p-1.5 hover:bg-gray-100 rounded text-gray-600 disabled:opacity-30 transition-all"
          >
            <ChevronRight size={20} />
          </button>
          {/* Kõik leheküljed ruudustikuna — sama, mis pildivaate tööriistaribal (#587) */}
          <div className="h-6 w-px bg-gray-200 mx-1" />
          <button
            onClick={handleOpenGridView}
            className="p-1.5 hover:bg-gray-100 rounded text-gray-600 transition-all"
            title={t('imageViewer.allPages')}
            aria-label={t('imageViewer.allPages')}
          >
            <LayoutGrid size={18} />
          </button>
        </div>

        <div className="flex items-center gap-2 justify-self-end">
          {/* Kasutaja menüü */}
          {user ? (
            <UserMenu />
          ) : (
            <button
              onClick={() => setShowLoginModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-primary-600 text-white rounded-md hover:bg-primary-700 font-medium text-sm transition-colors"
            >
              <LogIn size={16} />
              {t('auth:login.title')}
            </button>
          )}
          <LanguageSwitcher />
        </div>
      </div>

      {saveError && (
        <div className="px-4 py-2 shrink-0 z-40">
          <ErrorBanner message={saveError} onClose={() => setSaveError(null)} />
        </div>
      )}

      {/* Split View Content (desktop only) */}
      <div className="hidden md:flex flex-1 flex-row overflow-hidden relative z-0">
        {/* Left: Image Viewer */}
        <div className="w-full h-1/2 md:w-1/2 md:h-full border-b md:border-b-0 md:border-r border-gray-300 relative bg-slate-900">
          {/* Lisame errori käsitluse pildile, juhuks kui pildiserver ei tööta */}
          {page.image_url ? (
            <ImageViewer
              src={currentImageSrc}
              pageNum={page.page_number}
              skipFade={gridSelectedPage === page.page_number}
              onGridView={handleOpenGridView}
              onNavigate={(dir) => navigatePage(dir === 'next' ? 1 : -1)}
              isAdmin={isAdmin}
              onManage={() => navigate(buildManageLink(workId!, page.page_number))}
              workId={workId}
              imageFile={imageFileFromUrl(page.image_url)}
            />
          ) : (
            <div className="flex items-center justify-center h-full text-white/50">
              {t('info.noImage')}
            </div>
          )}
        </div>

        {/* Thumbnail grid overlay */}
        {isGridView && (
          <ThumbnailGrid
            pages={gridPages}
            currentPage={currentPageNum}
            loading={gridLoading}
            onSelectPage={handleSelectFromGrid}
            onClose={() => setIsGridView(false)}
            work={work}
            cols={gridCols}
            onColsChange={setGridCols}
          />
        )}

        {/* Right: Text Editor */}
        <div className="w-full h-1/2 md:w-1/2 md:h-full bg-white relative flex flex-col">
          {/* Aktiivne rida (#897): kursori rida sinisena alati toimetusrežiimis (index.css) */}
          <div className={`flex-1 min-h-0${canEditWork(user, work) ? ' vutt-active-line' : ''}`}>
          <TextEditor
            page={page}
            work={work}
            onSave={handleSave}
            onUnsavedChanges={setEditorChanges}
            onOpenMetaModal={isAtLeast(user?.role, 'admin') ? openMetaModal : undefined}
            readOnly={!canEditWork(user, work)}
            statusDirty={statusDirty}
            currentStatus={currentStatus}
            onStatusChange={user ? setCurrentStatus : undefined}
            triggerSave={editorSaveRef}
            onWorkUpdate={(updatedWork) => setWork(prev => prev ? { ...prev, ...updatedWork } : prev)}
            collections={collections}
            runGuarded={runGuarded}
            onNavigateToPage={(pageNo) => {
              setGridSelectedPage(null);
              runGuarded(() => navigate(`/work/${workId}/${pageNo}`, { replace: true }));
            }}
            onNavigateAfterSave={(pageNo) => {
              // Salvestus just õnnestus, aga `hasUnsavedChanges` on kuni järgmise
              // renderduseni veel true — ilma loata avaneks salvestamata dialoog.
              setGridSelectedPage(null);
              allowNextNavigation();
              navigate(`/work/${workId}/${pageNo}`, { replace: true });
            }}
            onPageRestored={(patch) => {
              setPage(prev => prev ? { ...prev, ...patch } : prev);
              // „Võta serveri versioon" (#455) võib staatust muuta
              if (patch.status) setCurrentStatus(patch.status);
            }}
          />
          </div>
        </div>
      </div>

      {/* Mobiil: tab-põhine read-only vaade */}
      <div className="md:hidden flex-1 overflow-hidden">
        <WorkspaceMobileView
          page={page}
          imageSrc={currentImageSrc}
          work={work}
          workId={workId!}
          currentPageNum={currentPageNum}
          onNavigatePage={navigatePage}
          onNavigateBack={handleNavigateBack}
          inputPage={inputPage}
          onInputPageChange={setInputPage}
          onPageInputSubmit={handlePageInputSubmit}
          gridPages={gridPages}
          gridLoading={gridLoading}
          onOpenGrid={handleOpenGridView}
          onSelectPage={handleSelectFromGrid}
          skipImageFade={gridSelectedPage === page.page_number}
        />
      </div>

      {/* Metaandmete muutmise modal */}
      {page && workId && authToken && (
        <MetadataModal
          isOpen={isMetaModalOpen}
          onClose={() => setIsMetaModalOpen(false)}
          page={page}
          work={work}
          workId={workId}
          authToken={authToken}
          userRole={user?.role || 'contributor'}
          collections={collections}
          onSaveSuccess={handleMetadataSaved}
        />
      )}

      {/* Salvestamata muudatuste dialoog */}
      <UnsavedChangesDialog {...dialogProps} />

      {/* Login modaal (sessioon aegunud või käsitsi avatud) */}
      {loginModal}
    </div>
  );
};

export default Workspace;