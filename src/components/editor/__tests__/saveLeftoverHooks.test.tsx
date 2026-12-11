/** @vitest-environment jsdom */
// D11-04 (#919): vastuse ootamise ajal trükitu jääb salvestamata tööks mõlemas
// vastuseharus ja lahkumissalvestus ei luba siis lahkuda.
import { describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { useRef } from 'react';
import { useEditorState } from '../useEditorState';
import { useEditorSave } from '../useEditorSave';
import type { PageFields, SaveOutcome } from '../pageConflict';
import { PageStatus, type Page } from '../../../types';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }));

const page = {
  id: 'p1', status: PageStatus.RAW, text_content: 'A', comments: [], page_tags: [], text_annotations: [],
} as unknown as Page;

type OnSave = (p: Page, base: PageFields) => Promise<SaveOutcome>;

function useRedaktor(onSave: OnSave) {
  const viewRef = useRef<EditorView | null>(null);
  if (!viewRef.current) viewRef.current = new EditorView({ state: EditorState.create({ doc: page.text_content }) });
  const commentFlushRef = useRef(null);
  const st = useEditorState({ page, viewRef });
  const save = useEditorSave({
    page, status: st.status, comments: st.comments, setComments: st.setComments,
    page_tags: st.page_tags, textAnnotations: st.textAnnotations,
    setTextAnnotations: st.setTextAnnotations, onSave,
    savedState: st.savedState, setSavedState: st.setSavedState, setPageTags: st.setPageTags,
    setIsDirty: st.setIsDirty, setIsSaving: st.setIsSaving,
    setSaveError: st.setSaveError, viewRef, commentFlushRef, authToken: 't',
  });
  return { st, save, viewRef };
}

function viivitatud(vastus: (saadetud: Page) => SaveOutcome) {
  let lopeta: () => void = () => {};
  const onSave = vi.fn<OnSave>((saadetud) => new Promise(res => { lopeta = () => res(vastus(saadetud)); }));
  return { onSave, lopeta: () => lopeta() };
}

describe.each([
  ['tavaline vastus', (_: Page): SaveOutcome => ({ merged: null })],
  ['liidetud vastus', (p: Page): SaveOutcome => ({ merged: {
    text_content: p.text_content, status: p.status, comments: [], page_tags: [], text_annotations: [],
  } })],
])('salvestuse ajal trükitu (%s)', (_nimi, vastus) => {
  it('jääb salvestamata tööks ja hoiatus jääb', async () => {
    const { onSave, lopeta } = viivitatud(vastus);
    const { result } = renderHook(() => useRedaktor(onSave));
    const view = result.current.viewRef.current!;
    view.dispatch({ changes: { from: 1, insert: 'B' } });          // „AB"
    act(() => { result.current.st.setIsDirty(true); });

    let pooleli!: Promise<boolean>;
    act(() => { pooleli = result.current.save.handleSave(); });
    view.dispatch({ changes: { from: 2, insert: 'C' } });          // „ABC" vastuse ootamise ajal
    let ok = false;
    await act(async () => { lopeta(); ok = await pooleli; });

    expect(ok).toBe(true);                                         // salvestus ise õnnestus
    expect(result.current.st.savedState.text).toBe('AB');
    expect(view.state.doc.toString()).toBe('ABC');
    expect(result.current.st.hasUnsavedChanges).toBe(true);
  });

  it('lahkumissalvestus ei luba lahkuda, kui midagi jäi salvestamata', async () => {
    const { onSave, lopeta } = viivitatud(vastus);
    const { result } = renderHook(() => useRedaktor(onSave));
    const view = result.current.viewRef.current!;
    view.dispatch({ changes: { from: 1, insert: 'B' } });

    let pooleli!: Promise<boolean>;
    act(() => { pooleli = result.current.save.handleSaveWithDrafts(); });
    view.dispatch({ changes: { from: 2, insert: 'C' } });
    let tohibLahkuda = true;
    await act(async () => { lopeta(); tohibLahkuda = await pooleli; });
    expect(tohibLahkuda).toBe(false);
  });

  it('ilma vahepealse trükkimiseta lubab lahkuda ja hoiatus kaob', async () => {
    const { onSave, lopeta } = viivitatud(vastus);
    const { result } = renderHook(() => useRedaktor(onSave));
    result.current.viewRef.current!.dispatch({ changes: { from: 1, insert: 'B' } });
    act(() => { result.current.st.setIsDirty(true); });
    let pooleli!: Promise<boolean>;
    act(() => { pooleli = result.current.save.handleSaveWithDrafts(); });
    let tohibLahkuda = false;
    await act(async () => { lopeta(); tohibLahkuda = await pooleli; });
    expect(tohibLahkuda).toBe(true);
    expect(result.current.st.hasUnsavedChanges).toBe(false);
  });
});
