/**
 * Teose halduse re-OCR: partii käivitus ja katkestamine, koondolek ning ootel
 * tulemuste hulgi-rakendamine/-tagasilükkamine (ADR 0015, 0029).
 */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { pollUntil } from '../../hooks/useJobPoll';
import {
  applyReocrResults, cancelReocrJob, discardReocrResults, getReocrStatus, startReocrBatch, WorkPageInfo,
} from '../../services/workApi';
import { applicableReocrPages, ReocrStatusResponse } from '../../utils/reocrStatus';

interface Options {
  workId: string | undefined;
  authToken: string | null;
  pages: WorkPageInfo[];
  selectedFiles: Set<string>;
  clearSelection: () => void;
  loadPages: () => Promise<unknown>;
  ocrModel: 'print' | 'hand';
}

export function useWorkReocr({
  workId, authToken, pages, selectedFiles, clearSelection, loadPages, ocrModel,
}: Options) {
  const { t } = useTranslation(['workspace', 'common']);
  const [reocrStatus, setReocrStatus] = useState<ReocrStatusResponse | null>(null);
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
      clearSelection();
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

  return {
    reocrStatus, batchConfirm, setBatchConfirm, batchError, batchProvider, setBatchProvider,
    batchCancelConfirm, setBatchCancelConfirm, batchCancelling, handleBatchReocr, handleCancelBatch,
    pendingConfirm, setPendingConfirm, pendingBusy, pendingError, pendingResult, setPendingResult,
    applicable, handleApplyAll, handleDiscardAll,
  };
}

export type WorkReocr = ReturnType<typeof useWorkReocr>;
