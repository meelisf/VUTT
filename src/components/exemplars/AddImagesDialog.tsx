/**
 * „Lisa pilte" (#888, 2. osa): failide üleslaadimine eksemplarile oma dialoogis — endine
 * „Muuda pilte" nimekirja ülaosa. Allika liik ja viide käivad kogu üleslaadimise kohta.
 */
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Upload, X } from 'lucide-react';
import { useNotify } from '../../contexts/FeedbackContext';
import { apiErrorMessage } from '../../services/apiClient';
import {
  uploadExemplarImages, type ExemplarManifest, type UploadSource,
} from '../../services/exemplarImagesService';

const UPLOAD_KINDS: UploadSource['kind'][] = ['photo', 'url', 'other'];

interface AddImagesDialogProps {
  workId: string;
  exemplarId: string;
  authToken: string | null;
  /** Kutsuja uuendab manifesti; dialoog suletakse kutsuja poolt. */
  onUploaded: (m: ExemplarManifest) => void;
  onClose: () => void;
}

const AddImagesDialog: React.FC<AddImagesDialogProps> = ({ workId, exemplarId, authToken, onUploaded, onClose }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const notify = useNotify();
  const [kind, setKind] = useState<UploadSource['kind']>('photo');
  const [ref, setRef] = useState('');
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const upload = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true);
    try {
      const src: UploadSource = { kind };
      if (ref.trim()) src.ref = ref.trim();
      const m = await uploadExemplarImages(workId, exemplarId, files, src, authToken);
      if (m.git_committed === false) notify(t('exemplarImages.editor.notCommitted'), 'warning');
      onUploaded(m);
    } catch (e) {
      notify(apiErrorMessage(e, t('exemplarImages.editor.error')), 'error');
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  };

  const input = 'border border-gray-300 rounded px-2 py-1 text-sm min-w-0';

  return (
    <div className="fixed inset-0 z-[1300] bg-black/40 flex items-center justify-center p-4" role="dialog" aria-modal="true"
      data-testid="add-images-dialog">
      <div className="bg-white rounded-lg shadow-xl w-full max-w-lg p-5 space-y-3">
        <div className="flex items-center">
          <h2 className="font-semibold text-gray-900">{t('exemplarImages.manage.addTitle')}</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label={t('common:buttons.close')}
            className="ml-auto p-1 rounded hover:bg-gray-100 disabled:opacity-40">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="rounded border-2 border-dashed border-gray-300 p-4 flex flex-wrap items-end gap-3"
          onDragOver={e => e.preventDefault()}
          onDrop={e => { e.preventDefault(); if (!busy) void upload(Array.from(e.dataTransfer.files)); }}>
          <label className="text-sm">
            <span className="block text-gray-600">{t('exemplarImages.editor.sourceKind')}</span>
            <select aria-label={t('exemplarImages.editor.sourceKind')} value={kind} disabled={busy} className={input}
              onChange={e => setKind(e.target.value as UploadSource['kind'])}>
              {UPLOAD_KINDS.map(k => <option key={k} value={k}>{t(`exemplarImages.editor.kinds.${k}`)}</option>)}
            </select>
          </label>
          <label className="text-sm flex-1 min-w-[12rem]">
            <span className="block text-gray-600">{t('exemplarImages.editor.uploadRef')}</span>
            <input aria-label={t('exemplarImages.editor.uploadRef')} value={ref} disabled={busy}
              className={`${input} w-full`} onChange={e => setRef(e.target.value)} />
          </label>
          <label className={`inline-flex items-center gap-2 px-3 py-1.5 rounded bg-primary-600 text-white text-sm hover:bg-primary-700 ${busy ? 'opacity-50' : 'cursor-pointer'}`}>
            <Upload className="w-4 h-4" /> {t('exemplarImages.editor.upload')}
            <input ref={fileInput} data-testid="exemplar-upload-input" type="file" multiple disabled={busy}
              accept="image/jpeg,image/png,image/tiff" className="hidden"
              onChange={e => void upload(Array.from(e.target.files ?? []))} />
          </label>
          <p className="w-full text-xs text-gray-500">{t('exemplarImages.editor.dropHint')}</p>
        </div>
      </div>
    </div>
  );
};

export default AddImagesDialog;
