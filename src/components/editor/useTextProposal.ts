/**
 * Agendi tekstiettepanek Workspace'i redaktoris (#641).
 *
 * Lehe avamisel küsitakse, kas sellel lehel on ülevaatust vajav (pending/stale)
 * ettepanek. Server tagastab lehe vaate JA selle vastu liidetud kandidaadi ühest
 * hetktõmmisest; need rakendatakse koos: vaade → salvestatud seis (`base`),
 * kandidaat → redaktori tekst (salvestamata muudatus, diff esile tõstetud).
 * Rakendub ainult puhtale lehele — salvestamata tööd üle ei kirjutata.
 * Lehe identiteet on `page.id` (ADR 0060: perioodiline token ei laadi uuesti).
 */
import { useCallback, useEffect, useRef, useState, type Dispatch, type MutableRefObject, type SetStateAction } from 'react';
import type { EditorView } from '@codemirror/view';
import type { Annotation, Page, TextAnnotation } from '../../types';
import type { LinkedEntity } from '../../types/LinkedEntity';
import type { ProposalRef } from '../../services/pageService';
import {
  acceptPack as acceptPackApi, getJobStatus, getReviewPage, listPacks, rejectPack as rejectPackApi, rejectPage,
  type ProposalJob, type ProposalPageReview, type TextProposalPack,
} from '../../services/textProposalService';
import type { RestoreResult } from './pageRestore';
import { pageFileFromImageUrl } from '../../services/workImageService';
import { pageSwapAnnotation } from './editorAnnotations';
import { setProposalBase } from './proposalDiffExtension';
import { useJobPoll } from '../../hooks/useJobPoll';
import type { EditorSavedState } from './useEditorSave';

interface UseTextProposalParams {
  page: Page;
  viewRef: MutableRefObject<EditorView | null>;
  /** Superadmin või agendi lipuga admin (ADR 0058 täiendused 2026-10-19, 2026-11-22). */
  enabled: boolean;
  token: string | null | undefined;
  hasUnsavedChanges: boolean;
  setSavedState: Dispatch<SetStateAction<EditorSavedState>>;
  setComments: (c: Annotation[]) => void;
  setTextAnnotations: (a: TextAnnotation[]) => void;
  setPageTags: (t: (string | LinkedEntity)[]) => void;
  setIsDirty: (d: boolean) => void;
  /** Workspace'i ühtne salvestamata muudatuste dialoog (salvesta / loobu / tühista). */
  runGuarded: (fn: () => void) => void;
  navigateToPage: (pageNo: number) => void;
  /** Navigeerimine kohe pärast EDUKAT salvestust: guardi lipp on alles järgmisel
   *  renderdusel puhas, seega peab kutsuja navigeerimise selgesõnaliselt lubama. */
  navigateAfterSave: (pageNo: number) => void;
  /** `handlePageRestored` (useEditorSave luuakse hiljem, seega ref). */
  onPageRefreshedRef: MutableRefObject<((r: RestoreResult) => void) | null>;
  saveWithDraftsRef: MutableRefObject<(() => Promise<boolean>) | null>;
  /** `?proposal=` (`/admin/agents` link): see pakk võidab, kui ta on teose ootel pakkide seas. */
  preferredProposalId?: string | null;
  pollMs?: number;
}

const REVIEW_STATES = new Set(['pending', 'stale']);

export const pageStem = (page: Page) => pageFileFromImageUrl(page.image_url || '').replace(/\.[^/.]+$/, '');

/** Järgmine ülevaatust vajav leht: enne sama pakk (edasi, siis ringiga algusest), siis teised pakid. */
export function findNextUnreviewed(
  pack: TextProposalPack | null, packs: TextProposalPack[], stem: string, pageNo: number,
): { proposalId: string; pageNo: number } | null {
  const ordered = pack ? [pack, ...packs.filter(p => p.proposal_id !== pack.proposal_id)] : packs;
  for (const p of ordered) {
    const open = p.pages.filter(pg => REVIEW_STATES.has(pg.state) && pg.stem !== stem);
    const hit = open.find(pg => pg.page_no > pageNo) ?? open[0];
    if (hit) return { proposalId: p.proposal_id, pageNo: hit.page_no };
  }
  return null;
}

export function useTextProposal({
  page, viewRef, enabled, token, hasUnsavedChanges,
  setSavedState, setComments, setTextAnnotations, setPageTags, setIsDirty,
  runGuarded, navigateToPage, navigateAfterSave, onPageRefreshedRef, saveWithDraftsRef,
  preferredProposalId = null, pollMs = 1500,
}: UseTextProposalParams) {
  const [job, setJob] = useState<ProposalJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pack, setPack] = useState<TextProposalPack | null>(null);
  /** Teose kõik ootel pakid — „Salvesta ja järgmine" läheb paki lõppedes järgmisse. */
  const [packs, setPacks] = useState<TextProposalPack[]>([]);
  const [review, setReview] = useState<ProposalPageReview | null>(null);
  const [pendingNotLoaded, setPendingNotLoaded] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [packPagesGone, setPackPagesGone] = useState(false);
  const tokenRef = useRef(token);
  tokenRef.current = token;
  const dirtyRef = useRef(hasUnsavedChanges);
  dirtyRef.current = hasUnsavedChanges;
  // Vastus kehtib ainult lehele, millele see küsiti (hilinenud vastus teisel lehel).
  const pageIdRef = useRef(page.id);
  pageIdRef.current = page.id;

  const workId = page.work_id;
  const stem = pageStem(page);
  // Eelistus elab ref'is koos teosega: lehepööre kaotab `?proposal=` URL-ist, aga
  // hook ei remount'u (ADR 0010) — eelistus püsib sama teose sees, teine teos lähtestab.
  const preferredRef = useRef<{ workId: string; id: string } | null>(null);
  const seenProposalIdRef = useRef<string | null>(null);
  if (seenProposalIdRef.current !== preferredProposalId) {
    seenProposalIdRef.current = preferredProposalId;
    if (preferredProposalId) preferredRef.current = { workId, id: preferredProposalId };
  }
  // „Salvesta ja järgmine" teise pakki: eelistus liigub kaasa alles siis, kui sihtleht on
  // avatud — muidu jääks eelmine pakk eelistatuks ja uue paki lehte ei laaditaks.
  const targetRef = useRef<{ workId: string; pageNo: number; id: string } | null>(null);
  if (targetRef.current?.workId === workId && targetRef.current.pageNo === page.page_number) {
    if (preferredRef.current?.workId === workId) preferredRef.current = { workId, id: targetRef.current.id };
    targetRef.current = null;
  }
  const preferredId = preferredRef.current?.workId === workId ? preferredRef.current.id : null;
  const choosePack = useCallback((packs: TextProposalPack[]) =>
    packs.find(p => p.proposal_id === preferredId) ?? packs[0] ?? null, [preferredId]);

  const apply = useCallback((r: ProposalPageReview) => {
    const view = viewRef.current;
    if (!view || !r.page || r.proposed_now === null) return;
    const p = r.page;
    setSavedState({ text: p.text_content, status: p.status, comments: p.comments,
      page_tags: p.page_tags, text_annotations: p.text_annotations });
    setComments(p.comments);
    setTextAnnotations(p.text_annotations);
    setPageTags(p.page_tags);
    // Ilma userEvent'ita (nagu re-OCR rakendus): sanitiseerijad ei puuduta,
    // tekst on serveris juba normaliseeritud. Dirty seatakse selgesõnaliselt.
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: r.proposed_now },
      effects: setProposalBase.of(p.text_content),
    });
    setIsDirty(true);
    setLoaded(true);
    setPendingNotLoaded(false);
  }, [viewRef, setSavedState, setComments, setTextAnnotations, setPageTags, setIsDirty]);

  const clearDiff = useCallback(() => {
    viewRef.current?.dispatch({ effects: setProposalBase.of(null) });
  }, [viewRef]);

  const load = useCallback(async () => {
    const t = tokenRef.current;
    const forPage = page.id;
    if (!enabled || !t || !workId) return;
    const packs = await listPacks(t, workId).catch(() => [] as TextProposalPack[]);
    if (pageIdRef.current !== forPage) return;
    setPacks(packs);
    const hasStem = (p: TextProposalPack) => p.pages.some(pg => pg.stem === stem && REVIEW_STATES.has(pg.state));
    const preferred = packs.find(p => p.proposal_id === preferredId) ?? null;
    let own: TextProposalPack | null;
    if (preferred) {
      // Paki nupud ja redaktori sisu peavad kuuluma SAMALE pakile: teise paki lehte ei laadita.
      setPack(preferred);
      own = hasStem(preferred) ? preferred : null;
      if (!own) {
        const first = preferred.pages.find(pg => REVIEW_STATES.has(pg.state));
        if (!first) return;
        const r = await getReviewPage(t, workId, preferred.proposal_id, first.stem).catch(() => null);
        if (r && r.page === null && pageIdRef.current === forPage) setPackPagesGone(true);
        return;
      }
    } else {
      own = packs.find(hasStem) ?? null;
      setPack(own ?? packs[0] ?? null);
    }
    if (!own) return;
    const r = await getReviewPage(t, workId, own.proposal_id, stem).catch(() => null);
    if (!r || pageIdRef.current !== forPage) return;
    setReview(r);
    if (r.state === 'pending' && r.proposed_now !== null) {
      if (dirtyRef.current) setPendingNotLoaded(true);
      else apply(r);
    }
  }, [enabled, page.id, workId, stem, apply, preferredId]);

  /** Pakkide loend pärast otsust. Lehe vahetuse järel hiline vastus ei tohi uue lehe
   * pakki asendada: paki nupud ja redaktori sisu peavad kuuluma SAMALE pakile. */
  const refreshPacks = useCallback(async () => {
    const t = tokenRef.current;
    const forPage = page.id;
    if (!t || !workId) return;
    const fresh = await listPacks(t, workId).catch(() => [] as TextProposalPack[]);
    if (pageIdRef.current !== forPage) return;
    setPacks(fresh);
    setPack(choosePack(fresh));
  }, [page.id, workId, choosePack]);

  useEffect(() => {
    setPack(null);
    setPacks([]);
    setReview(null);
    setError(null);
    setLoaded(false);
    setPendingNotLoaded(false);
    setPackPagesGone(false);
    clearDiff();
    void load();
    // Ainult lehe vahetus (ADR 0060): token/kasutaja uuendus ei laadi uuesti.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page.id, enabled]);

  // Viide salvestusele ainult siis, kui ettepanek ON redaktoris (või aegunud lehe
  // käsitsi ülevõtmisel) — laadimata ettepaneku kõrval on salvestus kasutaja oma töö.
  const activeRef: ProposalRef | null =
    review && (loaded || review.state === 'stale') ? { id: review.proposal_id, stem: review.stem } : null;

  /** „Lae ettepanek" — kutsuja on salvestamata muudatused juba lahendanud (dialoog).
   * Küsitakse UUESTI: dialoogi „Salvesta" muutis ketast ja vana vastus oleks vale
   * hetktõmmis (salvestatud seis + kandidaat peavad olema samast lugemisest). */
  const loadIntoEditor = useCallback(async () => {
    const t = tokenRef.current;
    const forPage = page.id;
    if (!review || !t) return;
    const r = await getReviewPage(t, review.work_id, review.proposal_id, review.stem).catch(() => null);
    if (!r || pageIdRef.current !== forPage) return;
    setReview(r);
    if (r.state === 'pending' && r.proposed_now !== null) apply(r);
    else setPendingNotLoaded(false);
  }, [review, apply, page.id]);

  /** Lehe tagasilükkamine: redaktor tagasi ketta tekstile. */
  const reject = useCallback(async () => {
    const t = tokenRef.current;
    if (!review || !t) return;
    await rejectPage(t, review.work_id, review.proposal_id, review.stem);
    const view = viewRef.current;
    if (view && loaded && review.page) {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: review.page.text_content },
        effects: setProposalBase.of(null),
        annotations: pageSwapAnnotation.of(true),
      });
      setIsDirty(false);
    } else {
      clearDiff();
    }
    setReview(null);
    setLoaded(false);
    setPendingNotLoaded(false);
    await refreshPacks();
  }, [review, loaded, viewRef, setIsDirty, clearDiff, refreshPacks]);

  /** Pärast edukat salvestust viitega: ettepanek on otsustatud, diff välja. */
  const afterSave = useCallback(async () => {
    clearDiff();
    setReview(null);
    setLoaded(false);
    await refreshPacks();
  }, [clearDiff, refreshPacks]);

  // Ülevaatust vajavad lehed teose järjekorras; praegune leht välja jäetud.
  const others = (pack?.pages ?? []).filter(pg => REVIEW_STATES.has(pg.state) && pg.stem !== stem);
  const nextPage = others.find(pg => pg.page_no > page.page_number);
  const prevPage = [...others].reverse().find(pg => pg.page_no < page.page_number);
  const next = nextPage ? () => navigateToPage(nextPage.page_no) : null;
  const prev = prevPage ? () => navigateToPage(prevPage.page_no) : null;
  // Aegunud lehte pakk ei kinnita — viide esimesele, kui ainult need on alles.
  const stalePage = others.find(pg => pg.state === 'stale');
  const openStale = stalePage ? () => navigateToPage(stalePage.page_no) : null;

  const nextUnreviewed = findNextUnreviewed(pack, packs, stem, page.page_number);
  const saveAndNext = async () => {
    const ok = await saveWithDraftsRef.current?.();
    if (!ok || !nextUnreviewed) return;
    targetRef.current = { workId, pageNo: nextUnreviewed.pageNo, id: nextUnreviewed.proposalId };
    navigateAfterSave(nextUnreviewed.pageNo);
  };

  /** Paki töö lõpus: aktiivne leht kettalt (salvestatud seis), pakk uuesti. */
  const refreshAfterJob = useCallback(async (proposalId: string) => {
    const t = tokenRef.current;
    if (!t || !workId) return;
    clearDiff();
    setReview(null);
    setLoaded(false);
    if (pack?.pages.some(pg => pg.stem === stem)) {
      const r = await getReviewPage(t, workId, proposalId, stem).catch(() => null);
      if (r?.page && pageIdRef.current === page.id) {
        onPageRefreshedRef.current?.({ content: r.page.text_content, textAnnotations: r.page.text_annotations,
          comments: r.page.comments, gitWarning: null });
      }
    }
    await load();
  }, [workId, pack, stem, page.id, clearDiff, onPageRefreshedRef, load]);

  const pollJob = useJobPoll();

  const poll = useCallback(async (proposalId: string) => {
    const t = tokenRef.current;
    if (!t || !workId) return;
    const res = await pollJob({
      request: () => getJobStatus(t, workId),
      isRunning: (st) => st.state === 'running',
      onStatus: setJob,
      intervalMs: pollMs,
    });
    if (res.kind === 'failed') {
      setJob(null);
      setError('job_status_unavailable');
    } else if (res.kind === 'finished') {
      await refreshAfterJob(proposalId);
    }
  }, [workId, pollMs, refreshAfterJob, pollJob]);

  /** „Kinnita kogu pakk": salvestamata muudatused lahendab ühtne dialoog ENNE. */
  const acceptPack = useCallback(() => {
    const proposalId = pack?.proposal_id;
    if (!proposalId || !workId) return;
    runGuarded(() => {
      void (async () => {
        const t = tokenRef.current;
        if (!t) return;
        setError(null);
        try {
          await acceptPackApi(t, workId, proposalId);
        } catch (e) {
          setError((e as Error).message);
          return;
        }
        setJob({ state: 'running', done: 0, total: 0 });
        await poll(proposalId);
      })();
    });
  }, [pack?.proposal_id, workId, runGuarded, poll]);

  const rejectPack = useCallback(async () => {
    const t = tokenRef.current;
    if (!pack || !t || !workId) return;
    try {
      await rejectPackApi(t, workId, pack.proposal_id);
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    const view = viewRef.current;
    if (view && loaded && review?.page) {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: review.page.text_content },
        effects: setProposalBase.of(null),
        annotations: pageSwapAnnotation.of(true),
      });
      setIsDirty(false);
    } else {
      clearDiff();
    }
    setReview(null);
    setLoaded(false);
    setPendingNotLoaded(false);
    await load();
  }, [pack, workId, viewRef, loaded, review, setIsDirty, clearDiff, load]);

  return {
    pack, review, pendingNotLoaded, packPagesGone, loaded, activeRef, job, error,
    loadIntoEditor, reject, rejectPack, acceptPack, saveAndNext, hasNextUnreviewed: nextUnreviewed !== null, next, prev, openStale, afterSave, reload: load,
  };
}
