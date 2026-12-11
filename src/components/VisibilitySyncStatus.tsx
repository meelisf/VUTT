import React, { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Check, Loader2 } from 'lucide-react';
import { FILE_API_URL } from '../config';
import { apiGet, apiPost } from '../services/apiClient';

/**
 * Kogu nähtavuse jõustumine otsingus (#918). Server kirjutab oleku
 * `state/visibility_sync.json`-i; „Salvesta" õnnestumine tähendab ainult faili
 * salvestust, otsingu filter kehtib alles `succeeded`-ist.
 */
export interface VisibilitySync {
  status: 'pending' | 'running' | 'succeeded' | 'failed';
  total?: number;
  failed_count?: number;
  error?: string | null;
}

/** Kas olek veel muutub (küsitleme uuesti)? */
export const isVisibilitySyncActive = (s: VisibilitySync | null | undefined): boolean =>
  s?.status === 'pending' || s?.status === 'running';

const POLL_MS = 2000;

interface Props {
  collectionId: string;
  token: string | null;
  /** PUT-i vastusest tulnud värske olek; muutub iga salvestusega. */
  initial?: VisibilitySync | null;
  canRetry: boolean;
}

const VisibilitySyncStatus: React.FC<Props> = ({ collectionId, token, initial, canRetry }) => {
  const { t } = useTranslation('admin');
  const [sync, setSync] = useState<VisibilitySync | null>(initial ?? null);
  const [retryError, setRetryError] = useState(false);

  const url = `${FILE_API_URL}/admin/collections/${encodeURIComponent(collectionId)}/visibility-sync`;

  // Kogu vahetus või uus salvestus: olek PUT-i vastusest, muidu küsi serverilt
  // (varasem ebaõnnestumine peab olema näha ka lehele tagasi tulles).
  useEffect(() => {
    let cancelled = false;
    setRetryError(false);
    if (initial) {
      setSync(initial);
      return;
    }
    setSync(null);
    apiGet<{ visibility_sync: VisibilitySync | null }>(url, { token, timeout: 10000 })
      .then(d => { if (!cancelled) setSync(d?.visibility_sync ?? null); })
      .catch(() => { /* olekurida jääb peitu */ });
    return () => { cancelled = true; };
  }, [url, token, initial]);

  const active = isVisibilitySyncActive(sync);
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      apiGet<{ visibility_sync: VisibilitySync | null }>(url, { token, timeout: 10000 })
        .then(d => { if (!cancelled) setSync(d?.visibility_sync ?? null); })
        .catch(() => { if (!cancelled) setSync(s => (s ? { ...s } : s)); }); // proovi uuesti
    }, POLL_MS);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [active, sync, url, token]);

  const retry = useCallback(async () => {
    setRetryError(false);
    try {
      const d = await apiPost<{ visibility_sync: VisibilitySync }>(url, {}, { token, timeout: 10000 });
      setSync(d?.visibility_sync ?? null);
    } catch {
      setRetryError(true);
    }
  }, [url, token]);

  if (!sync) return null;

  if (active) {
    return (
      <p className="text-xs text-gray-600 mt-1 flex items-center gap-1" role="status">
        <Loader2 size={12} className="animate-spin" />
        {sync.status === 'running' && sync.total != null
          ? t('collections.visibilitySync.running', { total: sync.total })
          : t('collections.visibilitySync.pending')}
      </p>
    );
  }
  if (sync.status === 'succeeded') {
    return (
      <p className="text-xs text-green-700 mt-1 flex items-center gap-1" role="status">
        <Check size={12} /> {t('collections.visibilitySync.succeeded')}
      </p>
    );
  }
  return (
    <div className="text-xs text-red-700 mt-1" role="alert">
      <p className="flex items-center gap-1">
        <AlertTriangle size={12} />
        {sync.error
          ? t('collections.visibilitySync.failedError', { error: sync.error })
          : t('collections.visibilitySync.failed', { count: sync.failed_count ?? 0 })}
      </p>
      {canRetry && (
        <button type="button" onClick={retry} className="mt-1 underline hover:no-underline">
          {t('collections.visibilitySync.retry')}
        </button>
      )}
      {retryError && <p>{t('collections.visibilitySync.retryError')}</p>}
    </div>
  );
};

export default VisibilitySyncStatus;
