/**
 * Lehtede lisamine olemasolevasse teosesse: pildid tükkidena või üks PDF
 * taustatööna (ADR 0074). PDF-i jälgija EI puuduta lehetoimingute ootel plaani.
 */
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useJobPoll } from '../../hooks/useJobPoll';
import { ApiError } from '../../services/apiClient';
import {
  addWorkPages, addWorkPdf, getWorkPageOpsStatus, PageOpsStatus, WorkPageInfo,
} from '../../services/workApi';
import type { Exemplar } from '../../types';
import { planChunks } from '../../utils/bulkAddChunks';
import { naturalCompare } from '../../utils/naturalSort';
import { afterToAnchor, classifyAddFiles } from './addFiles';
import { jobConflictAction } from './jobKind';

const CHUNK_MAX_FILES = 20;
const CHUNK_MAX_BYTES = 200 * 1024 * 1024;

interface Options {
  workId: string | undefined;
  authToken: string | null;
  pages: WorkPageInfo[];
  exemplars: Exemplar[];
  loadPages: () => Promise<unknown>;
  /** PDF-ist lisatud lehed jäävad valituks: pööre, poolitus ja OCR käivad kohe nende peal. */
  onInserted: (filenames: Set<string>) => void;
}

export function useWorkBulkAdd({ workId, authToken, pages, exemplars, loadPages, onInserted }: Options) {
  const { t } = useTranslation(['workspace', 'common']);
  const pollJob = useJobPoll();
  const [showAddForm, setShowAddForm] = useState(false);
  const [addAfterPage, setAddAfterPage] = useState<number>(-1);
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

  const closeAddForm = () => {
    setShowAddForm(false);
    setAddFiles([]);
    setAddAfterPage(-1);
    setAddOrigin('');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const cancelAddForm = () => {
    setShowAddForm(false);
    setAddFiles([]);
    setAddPageError(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const cancelUpload = () => { cancelRef.current = true; };

  /** Jälgib PDF-i renderdust kuni lõpuni; ka lehe värskenduse järel (`resumeFollower`). */
  const followPdf = async (total: number): Promise<void> => {
    if (!workId || !authToken) return;
    setAddingPage(true);
    setUploadProgress(null);
    setPdfProgress({ done: 0, total });
    const res = await pollJob<PageOpsStatus>({
      request: () => getWorkPageOpsStatus(workId, authToken),
      isRunning: (st) => st.state === 'running',
      onStatus: (st) => {
        if (st.state === 'running') setPdfProgress({ done: st.done ?? 0, total: st.total ?? total });
      },
      intervalMs: 1000,
    });
    if (res.kind === 'cancelled') return;   // leht on lahkunud
    // Olekut ei saanud lugeda: töö võib serveris veel käia — käsitlus nagu katkestusel.
    const st = res.kind === 'finished' ? res.status : null;
    let inserted: string[] | null = null;
    if (st?.state === 'done') {
      inserted = (st.result?.inserted ?? []).map((it) => it.filename);
      setAddPageResult(t('manage.addPdf.done', { count: inserted.length }));
    } else if (st?.state === 'error') {
      setAddPageError(st.code === 'anchor_missing'
        ? t('manage.addPdf.anchorMissing')
        : (st.error || t('manage.addPageError')));
    } else {
      setAddPageError(t(st ? 'manage.pageOps.interrupted' : 'manage.pageOps.statusUnavailable'));
    }
    await loadPages();
    if (inserted) {
      onInserted(new Set(inserted));
      setHighlightedFiles(new Set(inserted));
      closeAddForm();
    }
    setPdfProgress(null);
    setAddingPage(false);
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
      await followPdf(r.total);
    } catch (e: any) {
      setAddingPage(false);
      if (e instanceof ApiError && e.status === 409) {
        const st = await getWorkPageOpsStatus(workId, authToken).catch(() => null);
        const action = st ? jobConflictAction(st, 'add_pdf') : 'other';
        if (action === 'follow') { await followPdf(st?.total ?? 0); return; }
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

  return {
    showAddForm, setShowAddForm, addAfterPage, setAddAfterPage, addOrigin, setAddOrigin,
    addFiles, setAddFiles, showAllNames, setShowAllNames, uploadProgress, addingPage,
    addPageError, addPageResult, pdfProgress, highlightedFiles, fileInputRef,
    cancelAddForm, cancelUpload, followPdf, handleAddPage,
  };
}

export type WorkBulkAdd = ReturnType<typeof useWorkBulkAdd>;
