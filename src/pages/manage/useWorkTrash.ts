/**
 * Teose halduse prügikast: kustutatud lehed ja muudetud pildid ühe laadimisega.
 * Olek elab `WorkManage`-is (mitte vahekaardis), sest vahekaardi nupp näitab arvu
 * ja hulgikustutus värskendab juba laetud loendit.
 */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../../services/apiClient';
import {
  DeletedWorkPage, getDeletedWorkPages, getModifiedImages, ModifiedImage, restoreDeletedWorkPage,
} from '../../services/workApi';
import { restoreOriginalPageImage, RestoreResult } from '../../services/pageService';

interface Options {
  workId: string | undefined;
  authToken: string | null;
  /** Taastatud leht ilmub lehtede loendisse. */
  loadPages: () => Promise<unknown>;
  /** Originaali taastamine muudab pilti sama failinime all. */
  markImagesChanged: () => void;
}

export function useWorkTrash({ workId, authToken, loadPages, markImagesChanged }: Options) {
  const { t } = useTranslation(['workspace', 'common']);
  const [trashPages, setTrashPages] = useState<DeletedWorkPage[]>([]);
  const [trashLoading, setTrashLoading] = useState(false);
  const [trashLoaded, setTrashLoaded] = useState(false);
  const [trashError, setTrashError] = useState<string | null>(null);
  const [restoringPage, setRestoringPage] = useState<string | null>(null);
  const [restoreMessage, setRestoreMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [modifiedImages, setModifiedImages] = useState<ModifiedImage[]>([]);
  const [restoringOriginal, setRestoringOriginal] = useState<string | null>(null);

  const loadTrashPages = async () => {
    if (!workId || !authToken) return;
    setTrashLoading(true);
    setTrashError(null);
    try {
      const data = await getDeletedWorkPages(workId, authToken);
      if (data.status === 'success') {
        setTrashPages(data.pages || []);
        setTrashLoaded(true);
      } else {
        setTrashError(t('manage.trash.loadError'));
      }
      // Üks nupuvajutus laeb mõlemad plokid: kustutatud lehed JA muudetud pildid.
      const mi = await getModifiedImages(workId, authToken);
      setModifiedImages(mi.images ?? []);
    } catch {
      setTrashError(t('manage.trash.loadError'));
    } finally {
      setTrashLoading(false);
    }
  };

  const handleRestorePage = async (filename: string) => {
    if (!workId || !authToken) return;
    setRestoringPage(filename);
    setRestoreMessage(null);
    try {
      const data = await restoreDeletedWorkPage(workId, authToken, filename);
      if (data.status === 'success') {
        setRestoreMessage({ text: t('manage.trash.restoreSuccess', { name: filename }), ok: true });
        setTrashPages(prev => prev.filter(p => p.filename !== filename));
        // Uuenda lehekülgede nimekirja
        await loadPages();
      } else {
        setRestoreMessage({ text: `${t('manage.trash.restoreError')}: ${data.detail || data.message || ''}`, ok: false });
      }
    } catch (e) {
      // 409 (nt poolituse jääk) kannab serveri `detail`-teksti — just see ütleb
      // kasutajale, MIKS kirjet ei taastata. Üldine sõnum peidaks selle ära.
      const detail = e instanceof ApiError ? e.message : null;
      setRestoreMessage({ text: detail || t('manage.trash.restoreError'), ok: false });
    } finally {
      setRestoringPage(null);
    }
  };

  // Taastab lehe pildi ._originals pristine versiooni (Halda-vaate "Muudetud
  // pildid" plokk). Käsitleb kõiki vastuse kujusid nagu pildiredaktor
  // (PageImageEditorModal.doRestoreOriginal): {"found": false} JA
  // {"success": true, "restored": false, "reason": "no_original"} EI OLE õnnestumine.
  const handleRestoreOriginal = async (filename: string) => {
    if (!workId || !authToken) return;
    setRestoringOriginal(filename);
    setRestoreMessage(null);
    try {
      const r = await restoreOriginalPageImage(workId, filename, authToken) as RestoreResult & { found?: boolean };
      if (r.found === false) {
        setRestoreMessage({ text: t('manage.trash.restoreError'), ok: false });
        return;
      }
      if (!r.restored && r.reason === 'no_original') {
        setRestoreMessage({ text: t('manage.editor.noOriginal'), ok: false });
        return;
      }
      // Taastamine EI muuda ._originals faili, seega `v` jääb samaks — muutub
      // `v_current`. Laadi loend uuesti (kustutatud lehed + muudetud pildid koos)
      // ja tõsta thumbCacheBust, sest lehekülgede loend ja pildiredaktor saavad
      // pildid pildiserverist ega tea sellest muudatusest midagi.
      await loadTrashPages();
      markImagesChanged();
    } catch {
      // Erinevalt `handleRestorePage`-ist viskab `restoreOriginalPageImage`
      // (pageService.ts) alati lihtsa `Error`-i, mitte `ApiError`-i — serveri
      // `detail` siia kunagi ei jõua, seega jääbki üldsõnum ainsaks võimaluseks.
      setRestoreMessage({ text: t('manage.trash.restoreError'), ok: false });
    } finally {
      setRestoringOriginal(null);
    }
  };

  return {
    trashPages, trashLoading, trashLoaded, trashError, restoringPage, restoreMessage,
    modifiedImages, restoringOriginal, loadTrashPages, handleRestorePage, handleRestoreOriginal,
  };
}

export type WorkTrash = ReturnType<typeof useWorkTrash>;
