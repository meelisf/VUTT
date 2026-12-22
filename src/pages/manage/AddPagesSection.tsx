import React from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Plus } from 'lucide-react';
import type { WorkPageInfo } from '../../services/workApi';
import type { Exemplar } from '../../types';
import { naturalCompare } from '../../utils/naturalSort';
import ExemplarOriginSelect from './ExemplarOriginSelect';
import type { WorkBulkAdd } from './useWorkBulkAdd';

interface Props {
  pages: WorkPageInfo[];
  exemplars: Exemplar[];
  add: WorkBulkAdd;
}

/** Lehtede lisamise vorm lehtede vahekaardi all. */
const AddPagesSection: React.FC<Props> = ({ pages, exemplars, add }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const {
    showAddForm, setShowAddForm, addAfterPage, setAddAfterPage, addOrigin, setAddOrigin,
    addFiles, setAddFiles, showAllNames, setShowAllNames, uploadProgress, addingPage,
    addPageError, addPageResult, pdfProgress, fileInputRef,
    cancelAddForm, cancelUpload, handleAddPage,
  } = add;
  return (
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
              onClick={cancelAddForm}
              className="px-3 py-1.5 text-sm border border-gray-300 text-gray-600 rounded hover:bg-gray-50 transition-colors"
            >
              {t('common:buttons.cancel', 'Tühista')}
            </button>
            {uploadProgress && (
              <div className="flex items-center gap-3 text-sm text-gray-600">
                <span>{t('manage.addPagesProgress', uploadProgress)}</span>
                <button
                  type="button"
                  onClick={cancelUpload}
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
  );
};

export default AddPagesSection;
