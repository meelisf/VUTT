import { useCallback, useMemo, useRef, useState, type Dispatch, type MutableRefObject, type SetStateAction } from 'react';
import { useTranslation } from 'react-i18next';
import { ChangeSet } from '@codemirror/state';
import type { EditorView } from '@codemirror/view';
import type { Annotation, Page, PageStatus, TextAnnotation } from '../../types';
import type { LinkedEntity } from '../../types/LinkedEntity';
import { replyToComment } from '../../services/pageService';
import { pageSwapAnnotation } from './editorAnnotations';
import { recomputeScriptMode } from './scriptMode';
import { savedStateAfterRestore, type RestoreResult } from './pageRestore';
import {
  PageConflictError, annotationsForText, assembleChunks, baseFromSavedState, minimalTextChange, retryBase,
  type ChunkChoice, type PageFields, type SaveOutcome,
} from './pageConflict';

export interface EditorSavedState {
  /** Baastekst (laaditud või viimati salvestatud) — kolmesuunalise liitmise baas (#455). */
  text: string;
  status: PageStatus;
  comments: Annotation[];
  page_tags: (string | LinkedEntity)[];
  text_annotations: TextAnnotation[];
}

interface UseEditorSaveParams {
  page: Page;
  status: PageStatus;
  comments: Annotation[];
  setComments: (comments: Annotation[]) => void;
  page_tags: (string | LinkedEntity)[];
  textAnnotations: TextAnnotation[];
  setTextAnnotations: (annotations: TextAnnotation[]) => void;
  onSave: (updatedPage: Page, base: PageFields) => Promise<SaveOutcome>;
  /** Praegune salvestatud seis = kolmesuunalise liitmise baas (#455). */
  savedState: EditorSavedState;
  setSavedState: Dispatch<SetStateAction<EditorSavedState>>;
  setPageTags: (tags: (string | LinkedEntity)[]) => void;
  setIsDirty: (dirty: boolean) => void;
  setIsSaving: (saving: boolean) => void;
  setSaveError: (error: string | null) => void;
  viewRef: MutableRefObject<EditorView | null>;
  commentFlushRef: MutableRefObject<(() => Annotation[] | null) | null>;
  authToken?: string | null;
  /** Taastatud lehe väljad vanemale (Workspace `page`), vt `handlePageRestored`. */
  onPageRestored?: (patch: Partial<Page>) => void;
}

// Tekstiredaktori salvestusloogika ja korduvate savedState uuenduste keskne koht.
export function useEditorSave({
  page,
  status,
  comments,
  setComments,
  page_tags,
  textAnnotations,
  setTextAnnotations,
  onSave,
  savedState,
  setSavedState,
  setPageTags,
  setIsDirty,
  setIsSaving,
  setSaveError,
  viewRef,
  commentFlushRef,
  authToken,
  onPageRestored,
}: UseEditorSaveParams) {
  const { t } = useTranslation(['workspace', 'common']);
  const isSavingRef = useRef(false);
  // Baas loetakse salvestuse HETKEL (ref): callback'id ei pea iga seisumuutusega uuenema.
  const savedStateRef = useRef(savedState);
  savedStateRef.current = savedState;
  // Kokkupõrge ootab kasutaja otsust (PageConflictDialog). Hoiab kordussalvestuseks
  // vajaliku: saadetud leht, oodatud salvestatud seis, baas ja serveri seis.
  const [pageConflict, setPageConflict] = useState<{
    error: PageConflictError;
    updatedPage: Page;
    savedState: EditorSavedState;
    afterSave?: () => void;
    base: PageFields;
  } | null>(null);

  const makePage = useCallback((nextComments: Annotation[], nextTextAnnotations: TextAnnotation[]): Page => {
    const text = viewRef.current?.state.doc.toString() ?? '';
    return { ...page, text_content: text, status, comments: nextComments, page_tags, text_annotations: nextTextAnnotations };
  }, [page, status, page_tags, viewRef]);

  const formatSaveError = useCallback((e: any) => (
    t('editor.saveErrorWithMessage', { message: e.message || t('common:errors.unknownError') })
  ), [t]);

  /**
   * Salvestuse tulemus kahe küsimusena (D11-04):
   * - `saved` — server võttis salvestuse vastu ja `savedState` on uuendatud;
   * - `clean` — lisaks ei jäänud redaktorisse midagi salvestamata (keegi ei
   *   trükkinud vastuse ootamise ajal edasi). AINULT siis tohib lehelt lahkuda.
   * Teksti „puhtuse" otsustab ÜKS võrdlus mõlemas vastuseharus: redaktori tekst
   * vastuse saabumisel vs saadetud tekst. Workspace seda ise ei nulli.
   */
  const runSaveDetailed = useCallback(async (
    updatedPage: Page,
    nextSaved: Omit<EditorSavedState, 'text'>,
    afterSave?: () => void,
    baseOverride?: PageFields,
  ): Promise<{ saved: boolean; clean: boolean }> => {
    const NOT_SAVED = { saved: false, clean: false };
    if (isSavingRef.current) return NOT_SAVED;
    isSavingRef.current = true;
    setIsSaving(true);
    const base = baseOverride ?? baseFromSavedState(savedStateRef.current);
    try {
      const { merged } = await onSave(updatedPage, base);
      afterSave?.();
      // Lehe kirjastiil arvutatakse salvestamisel uuesti (ADR 0077, 2a).
      viewRef.current?.dispatch({ effects: recomputeScriptMode.of(null) });
      const saadetud = updatedPage.text_content;
      const editorText = viewRef.current ? viewRef.current.state.doc.toString() : saadetud;
      // Vastuse ootamise ajal trükitu jääb salvestamata tööks — mõlemas harus.
      const clean = editorText === saadetud;
      if (merged) {
        // Server liitis vahepealse ketta seisu (#455): see ON nüüd salvestatud
        // seis. Tekst pannakse redaktorisse SIIN — Workspace `page` kaudu see
        // ei jõuaks: `keepEditorText` näeb sissetulevat = salvestatud teksti ja
        // peab redaktori sisu salvestamata tööks (#612). Kui kasutaja trükkis
        // salvestuse ajal edasi, kaardistatakse serveri muudatus tema omade
        // peale: muidu kaoks kas tema trükitu või järgmine Ctrl+S kirjutaks
        // teise toimetaja read üle.
        const view = viewRef.current;
        if (view && merged.text_content !== saadetud) {
          const serveri = ChangeSet.of(minimalTextChange(saadetud, merged.text_content), saadetud.length);
          const vahepeal = ChangeSet.of(minimalTextChange(saadetud, editorText), saadetud.length);
          view.dispatch({ changes: serveri.map(vahepeal), annotations: pageSwapAnnotation.of(true) });
        }
        setComments(merged.comments);
        setTextAnnotations(merged.text_annotations);
        setPageTags(merged.page_tags);
        setSavedState({
          text: merged.text_content,
          status: merged.status,
          comments: merged.comments,
          page_tags: merged.page_tags,
          text_annotations: merged.text_annotations,
        });
      } else {
        setSavedState({ ...nextSaved, text: saadetud });
      }
      setIsDirty(!clean);
      return { saved: true, clean };
    } catch (e: any) {
      if (e instanceof PageConflictError) {
        // Midagi ei salvestatud; kasutaja otsustab dialoogis.
        setPageConflict({ error: e, updatedPage, savedState: { ...nextSaved, text: updatedPage.text_content }, afterSave, base });
        return NOT_SAVED;
      }
      console.error('Save error:', e);
      setSaveError(formatSaveError(e));
      return NOT_SAVED;
    } finally {
      isSavingRef.current = false;
      setIsSaving(false);
    }
  }, [formatSaveError, onSave, setComments, setIsDirty, setIsSaving, setPageTags, setSaveError, setSavedState, setTextAnnotations, viewRef]);

  /** Kas salvestus õnnestus (kohapeal jätkamiseks: Ctrl+S, annotatsioonid, konflikt). */
  const runSave = useCallback(async (...args: Parameters<typeof runSaveDetailed>): Promise<boolean> => (
    (await runSaveDetailed(...args)).saved
  ), [runSaveDetailed]);

  /** „Salvesta minu versioon": konfliktis üksustes võidab minu seis, teiste muudatused mujal jäävad. */
  const resolveConflictKeepMine = useCallback(async (): Promise<boolean> => {
    const c = pageConflict;
    if (!c) return false;
    setPageConflict(null);
    return runSave(c.updatedPage, c.savedState, c.afterSave, retryBase(c.base, c.error.current, c.error.fields));
  }, [pageConflict, runSave]);

  /** „Võta serveri versioon": redaktor võtab üle kettal oleva seisu; minu tekst lõikelauale. */
  const resolveConflictTakeTheirs = useCallback(async () => {
    const c = pageConflict;
    if (!c) return;
    setPageConflict(null);
    try {
      await navigator.clipboard?.writeText(c.updatedPage.text_content || '');
    } catch {
      // Lõikelaud on turvavõrk, mitte eeltingimus.
    }
    const cur = c.error.current;
    setComments(cur.comments);
    setTextAnnotations(cur.text_annotations);
    setPageTags(cur.page_tags);
    setSavedState({
      text: cur.text_content, status: cur.status, comments: cur.comments,
      page_tags: cur.page_tags, text_annotations: cur.text_annotations,
    });
    setIsDirty(false);
    const view = viewRef.current;
    if (view && view.state.doc.toString() !== cur.text_content) {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: cur.text_content },
        annotations: pageSwapAnnotation.of(true),
      });
    }
    onPageRestored?.({
      text_content: cur.text_content, status: cur.status, comments: cur.comments,
      page_tags: cur.page_tags, text_annotations: cur.text_annotations,
    });
  }, [onPageRestored, pageConflict, setComments, setIsDirty, setPageTags, setSavedState, setTextAnnotations, viewRef]);

  /**
   * Tükkide kaupa lahendus (#612): kokku pandud tekst läheb redaktorisse
   * SALVESTAMATA — kasutaja kontrollib ja salvestab ise. Baas = vana baas, kus
   * konfliktsed üksused on serveri omad: järgmisel Ctrl+S-il võidab nendes
   * redaktori seis, teiste muudatused mujal liidetakse edasi.
   */
  const resolveConflictWithChoices = useCallback((choices: ChunkChoice[]) => {
    const c = pageConflict;
    const chunks = c?.error.textChunks;
    if (!c || !chunks) return;
    setPageConflict(null);
    const cur = c.error.current;
    const tekst = assembleChunks(chunks, choices);
    const view = viewRef.current;
    if (view) {
      const praegu = view.state.doc.toString();
      if (praegu !== tekst) {
        view.dispatch({ changes: minimalTextChange(praegu, tekst), annotations: pageSwapAnnotation.of(true) });
      }
    }
    setTextAnnotations(annotationsForText(
      tekst, c.updatedPage.text_annotations || [], cur.text_annotations, c.updatedPage.text_content,
    ));
    const { text_content: baasTekst, ...baas } = retryBase(c.base, cur, c.error.fields);
    setSavedState({ ...baas, text: baasTekst });
    setIsDirty(true);
  }, [pageConflict, setIsDirty, setSavedState, setTextAnnotations, viewRef]);

  const cancelConflict = useCallback(() => setPageConflict(null), []);

  // Stabiilne identiteet: dialoog lähtestab valikud uue kokkupõrke peale.
  const conflictView = useMemo(() => (pageConflict ? {
    fields: pageConflict.error.fields,
    current: pageConflict.error.current,
    textChunks: pageConflict.error.textChunks,
    theirsLast: pageConflict.error.theirsLast,
  } : null), [pageConflict]);

  const handleSave = useCallback(async (): Promise<boolean> => {
    const updatedPage = makePage(comments, textAnnotations);
    return runSave(updatedPage, { status, comments, page_tags, text_annotations: textAnnotations });
  }, [comments, makePage, page_tags, runSave, status, textAnnotations]);

  // Salvestus LAHKUMISEKS („Salvesta ja jätka", ettepaneku järgmine leht): enne
  // salvestust liidab kommentaari-mustandi kommentaaride hulka, et see ei läheks
  // kaduma. `true` AINULT siis, kui salvestus õnnestus JA midagi ei jäänud
  // salvestamata (D11-04) — muidu kaoks vastuse ootamise ajal trükitu lahkumisel.
  const handleSaveWithDrafts = useCallback(async (): Promise<boolean> => {
    if (isSavingRef.current) return false;
    const flushed = commentFlushRef.current?.() ?? null;
    const effectiveComments = flushed ?? comments;
    const updatedPage = makePage(effectiveComments, textAnnotations);
    const { saved, clean } = await runSaveDetailed(
      updatedPage,
      { status, comments: effectiveComments, page_tags, text_annotations: textAnnotations },
      flushed ? () => setComments(flushed) : undefined,
    );
    return saved && clean;
  }, [commentFlushRef, comments, makePage, page_tags, runSaveDetailed, setComments, status, textAnnotations]);

  // Annotatsioonide kohene salvestus (möödub state async viivitusest)
  const handleSaveAnnotations = useCallback(async (updatedComments: Annotation[]) => {
    const updatedPage = makePage(updatedComments, textAnnotations);
    await runSave(updatedPage, { status, comments: updatedComments, page_tags, text_annotations: textAnnotations });
  }, [makePage, page_tags, runSave, status, textAnnotations]);

  const handleSaveTextAnnotations = useCallback(async (updatedTextAnnotations: TextAnnotation[]) => {
    const updatedPage = makePage(comments, updatedTextAnnotations);
    await runSave(
      updatedPage,
      { status, comments, page_tags, text_annotations: updatedTextAnnotations },
      () => setTextAnnotations(updatedTextAnnotations),
    );
  }, [comments, makePage, page_tags, runSave, setTextAnnotations, status]);

  const handleDeleteAndSaveTextAnnotation = useCallback(async (
    annId: number,
    removeAnnotationFromEditor: (annId: number) => void,
  ) => {
    // removeAnnotationFromEditor dispatch on CM6-s sünkroonne — tekst loetakse pärast dispatch'i.
    removeAnnotationFromEditor(annId);
    const updated = textAnnotations.filter(a => a.id !== annId);
    setTextAnnotations(updated);
    const updatedPage = makePage(comments, updated);
    await runSave(updatedPage, { status, comments, page_tags, text_annotations: updated });
  }, [comments, makePage, page_tags, runSave, setTextAnnotations, status, textAnnotations]);

  const handleCommentsRestored = useCallback((updatedComments: Annotation[]) => {
    setComments(updatedComments);
    // Server muutis AINULT kommentaare: ülejäänud baas jääb kettal olevaks (#455).
    setSavedState(prev => ({ ...prev, comments: updatedComments }));
  }, [setComments, setSavedState]);

  /**
   * Git-taaste (#375). Server on versiooni JUBA salvestanud ja commitinud,
   * seega on see salvestatud seis, mitte salvestamata muudatus:
   * - tekst asendatakse `pageSwapAnnotation`-iga (programmaatiline, ei märgi dirty-ks);
   * - kirjed ja lepitusel tekkinud kommentaarid võetakse serveri vastusest;
   * - vanema `page` saab sama teksti — muidu paneks järgmine `page`-objekti
   *   asendus samal lehel (nt metaandmete salvestus) vana teksti redaktorisse
   *   tagasi (`useEditorState` sünkroniseerib `page.text_content`-i järgi).
   */
  const handlePageRestored = useCallback((r: RestoreResult) => {
    const view = viewRef.current;
    if (view && view.state.doc.toString() !== r.content) {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: r.content },
        annotations: pageSwapAnnotation.of(true),
      });
    }
    if (r.textAnnotations) setTextAnnotations(r.textAnnotations);
    if (r.comments) setComments(r.comments);
    setSavedState(prev => savedStateAfterRestore(prev, r));
    setIsDirty(false);
    onPageRestored?.({
      text_content: r.content,
      ...(r.textAnnotations ? { text_annotations: r.textAnnotations } : {}),
      ...(r.comments ? { comments: r.comments } : {}),
    });
  }, [onPageRestored, setComments, setIsDirty, setSavedState, setTextAnnotations, viewRef]);

  const handleReplyToComment = useCallback(async (commentId: string, replyText: string) => {
    if (!authToken) throw new Error(t('saveError.tokenMissing'));
    const updatedComments = await replyToComment(page, commentId, replyText, authToken);
    setComments(updatedComments);
    // Server muutis AINULT kommentaare: ülejäänud baas jääb kettal olevaks (#455).
    setSavedState(prev => ({ ...prev, comments: updatedComments }));
  }, [authToken, page, setComments, setSavedState, t]);

  return {
    isSavingRef,
    handleSave,
    handleSaveWithDrafts,
    handleSaveAnnotations,
    handleSaveTextAnnotations,
    handleDeleteAndSaveTextAnnotation,
    handleCommentsRestored,
    handlePageRestored,
    handleReplyToComment,
    pageConflict: conflictView,
    resolveConflictWithChoices,
    resolveConflictKeepMine,
    resolveConflictTakeTheirs,
    cancelConflict,
  };
}
