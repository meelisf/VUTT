/**
 * Eksemplari piltide hõljuv tegevusriba (#888, 2. osa) — teose halduse `PageActionBar`
 * kuju ja sõnastus: valik → „Liiguta [nr] pildi järele" → mustandjärjekord →
 * „Salvesta järjekord" / „Tühista muudatused"; „Kustuta valitud" kinnitusreaga.
 * Puhtalt esitluslik — olek elab `ExemplarMaterial`-is.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowUpDown, Loader2, Trash2, X } from 'lucide-react';
import FloatingActionBar from '../pagePrep/FloatingActionBar';

export interface ExemplarImageActionBarProps {
  selectedCount: number;
  onClearSelection: () => void;
  moveTarget: string;
  setMoveTarget: (v: string) => void;
  moveCanApply: boolean;
  moveHintText: string | null;
  onMove: () => void;
  orderDirty: boolean;
  changedCount: number;
  orderSaving: boolean;
  onOrderSave: () => void;
  onOrderDiscard: () => void;
  deleteConfirm: boolean;
  deleting: boolean;
  onDeleteClick: () => void;
  onDeleteGo: () => void;
  onDeleteCancel: () => void;
}

const ExemplarImageActionBar: React.FC<ExemplarImageActionBarProps> = (p) => {
  const { t } = useTranslation(['workspace', 'common']);
  const hasSelection = p.selectedCount > 0;
  if (!hasSelection && !p.orderDirty) return null;
  const opBtn = 'flex items-center gap-1.5 px-2.5 py-1 text-sm border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-40 rounded';

  return (
    <FloatingActionBar className="overflow-hidden">
      {p.deleteConfirm && hasSelection && (
        <div className="px-4 py-3 bg-red-50 border-b border-red-200 flex flex-wrap items-center gap-3">
          <span className="text-sm text-red-800">{t('exemplarImages.manage.deleteConfirm', { count: p.selectedCount })}</span>
          <button type="button" onClick={p.onDeleteGo} disabled={p.deleting} data-testid="image-delete-go"
            className="px-3 py-1 text-sm bg-red-600 hover:bg-red-700 disabled:opacity-50 text-white rounded">
            {p.deleting ? <Loader2 size={13} className="animate-spin inline" /> : t('manage.bulkDelete.button')}
          </button>
          <button type="button" onClick={p.onDeleteCancel} disabled={p.deleting}
            className="px-3 py-1 text-sm border border-gray-300 text-gray-600 rounded hover:bg-gray-50">
            {t('common:buttons.cancel')}
          </button>
        </div>
      )}

      {p.orderDirty && (
        <div className="px-4 py-2.5 bg-amber-50 border-b border-amber-200 flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="flex items-center gap-1.5 text-sm font-medium text-amber-800">
            <ArrowUpDown size={15} />
            {t('exemplarImages.manage.changedSummary', { count: p.changedCount })}
          </span>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" onClick={p.onOrderDiscard} disabled={p.orderSaving}
              className="px-3 py-1 text-sm border border-gray-300 text-gray-600 rounded hover:bg-gray-50 disabled:opacity-50">
              {t('manage.reorder.discard')}
            </button>
            <button type="button" onClick={p.onOrderSave} disabled={p.orderSaving}
              className="flex items-center gap-1.5 px-3 py-1 text-sm bg-amber-500 hover:bg-amber-600 disabled:opacity-50 text-white rounded">
              {p.orderSaving ? <Loader2 size={14} className="animate-spin" /> : <ArrowUpDown size={14} />}
              {t('manage.reorderSave')}
            </button>
          </div>
        </div>
      )}

      {hasSelection && (
        <div className="px-4 py-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-sm font-medium text-gray-800">{t('exemplarImages.manage.selected', { count: p.selectedCount })}</span>
          <button type="button" onClick={p.onClearSelection} aria-label={t('exemplarImages.manage.clearSelection')}
            title={t('exemplarImages.manage.clearSelection')} className="p-1 rounded text-gray-500 hover:bg-gray-100">
            <X size={14} />
          </button>
          <label className="flex items-center gap-1.5 text-sm text-gray-700">
            <input type="text" inputMode="numeric" value={p.moveTarget} placeholder={t('manage.move.placeholder')}
              onChange={e => p.setMoveTarget(e.target.value)} aria-label={t('exemplarImages.manage.moveLabel')}
              onKeyDown={e => { if (e.key === 'Enter' && p.moveCanApply) p.onMove(); }}
              className="w-14 text-sm text-center border border-gray-300 rounded px-1 py-0.5" />
            {t('exemplarImages.manage.moveLabel')}
          </label>
          <button type="button" onClick={p.onMove} disabled={!p.moveCanApply} className={opBtn}>
            <ArrowUpDown size={14} />{t('manage.move.button')}
          </button>
          {p.moveHintText && <span className="text-xs text-amber-700">{p.moveHintText}</span>}
          <button type="button" onClick={p.onDeleteClick} disabled={p.orderDirty || p.deleting}
            title={p.orderDirty ? t('manage.bulkDelete.draftBlocked') : undefined}
            className="ml-auto flex items-center gap-1.5 px-2.5 py-1 text-sm text-red-700 hover:bg-red-50 disabled:opacity-40 rounded">
            <Trash2 size={14} />{t('manage.bulkDelete.button')}
          </button>
        </div>
      )}
    </FloatingActionBar>
  );
};

export default ExemplarImageActionBar;
