/** @vitest-environment jsdom */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../services/apiClient';

const api = vi.hoisted(() => ({
  getDeletedWorkPages: vi.fn(), getModifiedImages: vi.fn(), restoreDeletedWorkPage: vi.fn(),
  restoreOriginalPageImage: vi.fn(),
}));
vi.mock('../../../services/workApi', () => api);
vi.mock('../../../services/pageService', () => ({ restoreOriginalPageImage: api.restoreOriginalPageImage }));
const t = (k: string) => k;
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t }) }));

import { useWorkTrash } from '../useWorkTrash';

const page = (filename: string) => ({ filename, base_name: filename, reason: 'deleted', restorable: true, v: 1 });
const setup = () => {
  const loadPages = vi.fn().mockResolvedValue([]);
  const markImagesChanged = vi.fn();
  const { result } = renderHook(() => useWorkTrash({ workId: 'w1', authToken: 'tok', loadPages, markImagesChanged }));
  return { result, loadPages, markImagesChanged };
};

beforeEach(() => {
  vi.resetAllMocks();
  api.getDeletedWorkPages.mockResolvedValue({ status: 'success', pages: [page('a.txt'), page('b.txt')] });
  api.getModifiedImages.mockResolvedValue({ status: 'success', images: [{ filename: 'c.jpg' }] });
});

describe('useWorkTrash', () => {
  it('laeb kustutatud lehed ja muudetud pildid koos', async () => {
    const { result } = setup();
    expect(result.current.trashLoaded).toBe(false);
    await act(() => result.current.loadTrashPages());
    expect(result.current.trashPages).toHaveLength(2);
    expect(result.current.modifiedImages).toHaveLength(1);
    expect(result.current.trashLoaded).toBe(true);
  });

  it('taastatud leht kaob loendist ja lehed laetakse uuesti', async () => {
    api.restoreDeletedWorkPage.mockResolvedValue({ status: 'success' });
    const { result, loadPages } = setup();
    await act(() => result.current.loadTrashPages());
    await act(() => result.current.handleRestorePage('a.txt'));
    expect(result.current.trashPages.map(p => p.filename)).toEqual(['b.txt']);
    expect(loadPages).toHaveBeenCalledTimes(1);
    expect(result.current.restoreMessage?.ok).toBe(true);
  });

  it('409 näitab serveri selgitust ja kirje jääb alles', async () => {
    api.restoreDeletedWorkPage.mockRejectedValue(new ApiError('Poolituse jääk', 409));
    const { result, loadPages } = setup();
    await act(() => result.current.loadTrashPages());
    await act(() => result.current.handleRestorePage('a.txt'));
    expect(result.current.restoreMessage).toEqual({ text: 'Poolituse jääk', ok: false });
    expect(result.current.trashPages).toHaveLength(2);
    expect(loadPages).not.toHaveBeenCalled();
  });

  it.each([
    [{ found: false }, 'manage.trash.restoreError'],
    [{ success: true, restored: false, reason: 'no_original' }, 'manage.editor.noOriginal'],
  ])('originaali puudumine %j ei ole õnnestumine', async (response, text) => {
    api.restoreOriginalPageImage.mockResolvedValue(response);
    const { result, markImagesChanged } = setup();
    await act(() => result.current.handleRestoreOriginal('c.jpg'));
    expect(result.current.restoreMessage).toEqual({ text, ok: false });
    expect(markImagesChanged).not.toHaveBeenCalled();
  });

  it('originaali taastamine värskendab loendit ja pilte', async () => {
    api.restoreOriginalPageImage.mockResolvedValue({ success: true, restored: true });
    const { result, markImagesChanged } = setup();
    await act(() => result.current.handleRestoreOriginal('c.jpg'));
    expect(api.getModifiedImages).toHaveBeenCalledTimes(1);
    expect(markImagesChanged).toHaveBeenCalledTimes(1);
  });
});
