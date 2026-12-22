import React from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import type { WorkReocr } from './useWorkReocr';

/** Re-OCR partii edenemine + ootel tulemuste hulgitegevused lehtede ruudustiku kohal. */
const ReocrStatusPanel: React.FC<{ reocr: WorkReocr }> = ({ reocr }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const {
    reocrStatus, batchCancelConfirm, setBatchCancelConfirm, batchCancelling, handleCancelBatch,
    pendingConfirm, setPendingConfirm, pendingBusy, pendingError, pendingResult, setPendingResult,
    applicable, handleApplyAll, handleDiscardAll,
  } = reocr;
  return (
    <>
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
    </>
  );
};

export default ReocrStatusPanel;
