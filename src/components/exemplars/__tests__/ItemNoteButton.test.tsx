/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));

import ItemNoteButton from '../ItemNoteButton';
import type { Annotation } from '../../../types';

afterEach(cleanup);

function imageProps(over: Record<string, unknown> = {}) {
  return {
    kind: 'image' as const, imageId: 'a', canEdit: true,
    onSave: vi.fn(async () => ({ ok: true as const })),
    registerDraft: vi.fn(),
    guard: (fn: () => void) => fn(),
    ...over,
  };
}

describe('ItemNoteButton (pilt)', () => {
  it('märkega pilt: kollane „Märge"', () => {
    render(<ItemNoteButton {...imageProps({ note: 'Lk 5 puudu', canEdit: false })} />);
    const b = screen.getByTestId('item-note-button');
    expect(b.getAttribute('data-has-note')).toBe('true');
    fireEvent.click(b);
    expect(screen.getByText('Lk 5 puudu')).toBeTruthy();
    expect(screen.queryByText('exemplarNote.edit')).toBeNull();
  });

  it('lugejale märketa pildil nuppu pole', () => {
    render(<ItemNoteButton {...imageProps({ canEdit: false })} />);
    expect(screen.queryByTestId('item-note-button')).toBeNull();
  });

  it('toimetaja salvestab märke: baas avamisel, mustand teatatakse', async () => {
    const p = imageProps();
    render(<ItemNoteButton {...p} />);
    fireEvent.click(screen.getByTestId('item-note-button'));
    fireEvent.change(screen.getByLabelText('exemplarNote.note'), { target: { value: 'x' } });
    expect(p.registerDraft).toHaveBeenLastCalledWith(expect.any(String), expect.any(Function));
    fireEvent.click(screen.getByText('common:buttons.save'));
    await waitFor(() => expect(p.onSave).toHaveBeenCalledWith('a', { note: '', label: '' }, { note: 'x', label: '' }));
    await waitFor(() => expect(p.registerDraft).toHaveBeenLastCalledWith(expect.any(String), null));
  });

  it('konflikt: tekst jääb, serveri väärtus kõrval; „Kirjuta üle" kasutab värsket baasi', async () => {
    const onSave = vi.fn()
      .mockResolvedValueOnce({ ok: false, fresh: { note: 'B', label: '' } })
      .mockResolvedValueOnce({ ok: true });
    render(<ItemNoteButton {...imageProps({ onSave })} />);
    fireEvent.click(screen.getByTestId('item-note-button'));
    fireEvent.change(screen.getByLabelText('exemplarNote.note'), { target: { value: 'x' } });
    fireEvent.click(screen.getByText('common:buttons.save'));
    await screen.findByText('B');
    expect((screen.getByLabelText('exemplarNote.note') as HTMLTextAreaElement).value).toBe('x');
    fireEvent.click(screen.getByText('exemplarNote.overwrite'));
    await waitFor(() => expect(onSave).toHaveBeenLastCalledWith('a', { note: 'B', label: '' }, { note: 'x', label: '' }));
  });

  it('mustandiga tühistus käib valvuri kaudu', () => {
    const guard = vi.fn();
    render(<ItemNoteButton {...imageProps({ guard })} />);
    fireEvent.click(screen.getByTestId('item-note-button'));
    fireEvent.change(screen.getByLabelText('exemplarNote.note'), { target: { value: 'x' } });
    fireEvent.click(screen.getByText('common:buttons.cancel'));
    expect(guard).toHaveBeenCalledTimes(1);
  });
});

describe('ItemNoteButton (teose leht)', () => {
  const c = (id: string, text: string): Annotation => ({ id, text, author: 'A', created_at: '2026-12-03T10:00:00' });

  it('kommentaaridega leht: loend lugemiseks + link', () => {
    render(<ItemNoteButton kind="page" comments={[c('1', 'esimene'), c('2', 'teine')]} workspaceHref="/work/w1/3?notes=add" />);
    const b = screen.getByTestId('item-note-button');
    expect(b.textContent).toContain('exemplarNote.pageComments');
    expect(b.getAttribute('data-has-note')).toBe('true');
    fireEvent.click(b);
    expect(screen.getByText('esimene')).toBeTruthy();
    expect(screen.getByText('exemplarNote.addOnWorkspace').closest('a')?.getAttribute('href')).toBe('/work/w1/3?notes=add');
  });

  it('muutmisõiguseta: linki pole; kommentaarideta → nuppu pole', () => {
    const { unmount } = render(<ItemNoteButton kind="page" comments={[c('1', 'x')]} />);
    fireEvent.click(screen.getByTestId('item-note-button'));
    expect(screen.queryByText('exemplarNote.addOnWorkspace')).toBeNull();
    unmount();
    render(<ItemNoteButton kind="page" comments={[]} />);
    expect(screen.queryByTestId('item-note-button')).toBeNull();
  });
});
