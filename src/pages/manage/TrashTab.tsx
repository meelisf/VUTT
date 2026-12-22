import React from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, RefreshCw } from 'lucide-react';
import type { ImageToken } from '../../utils/imageTokenUrl';
import { ruhmita } from './trashGrouping';
import TrashDeletedPages from './TrashDeletedPages';
import TrashModifiedImages from './TrashModifiedImages';
import TrashSplitRemnants from './TrashSplitRemnants';
import DeleteWorkSection from './DeleteWorkSection';
import type { WorkTrash } from './useWorkTrash';
import type { DeleteWorkState } from './useDeleteWork';

interface Props {
  workId: string;
  workTitle: string;
  imageTicket: ImageToken | null;
  trash: WorkTrash;
  deletion: DeleteWorkState;
}

/** Teose halduse prügikasti vahekaart + ohutsoon (terve teose kustutamine). */
const TrashTab: React.FC<Props> = ({ workId, workTitle, imageTicket, trash, deletion }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const {
    trashPages, trashLoading, trashLoaded, trashError, restoringPage, restoreMessage,
    modifiedImages, restoringOriginal, loadTrashPages, handleRestorePage, handleRestoreOriginal,
  } = trash;
  return (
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
            <TrashDeletedPages pages={deleted} workId={workId} ticket={imageTicket}
              restoringPage={restoringPage} onRestore={handleRestorePage} t={t} />
            <TrashModifiedImages images={modifiedImages} workId={workId} ticket={imageTicket}
              restoringOriginal={restoringOriginal} onRestoreOriginal={handleRestoreOriginal} t={t} />
            <TrashSplitRemnants pages={split} workId={workId} ticket={imageTicket} t={t} />
          </>
        );
      })()}

      <DeleteWorkSection workId={workId} workTitle={workTitle} deletion={deletion} />
    </>
  );
};

export default TrashTab;
