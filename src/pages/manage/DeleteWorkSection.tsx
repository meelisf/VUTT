import React from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Loader2 } from 'lucide-react';
import type { DeleteWorkState } from './useDeleteWork';

interface Props {
  workId: string;
  workTitle: string;
  deletion: DeleteWorkState;
}

/** Ohutsoon prügikasti vahekaardi all: kustutamine nõuab kinnitussõna. */
const DeleteWorkSection: React.FC<Props> = ({ workId, workTitle, deletion }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const {
    deleteWorkConfirm, setDeleteWorkConfirm, deleteWorkInput, setDeleteWorkInput,
    deletingWork, deleteWorkError, setDeleteWorkError, handleDeleteWork,
  } = deletion;
  return (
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
  );
};

export default DeleteWorkSection;
