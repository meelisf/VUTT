/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));
vi.mock('../../ImageViewer', () => ({ default: ({ src }: { src: string }) => <img data-testid="viewer" src={src} /> }));

import ExemplarImageModal from '../ExemplarImageModal';
import type { Sequence } from '../exemplarSequences';

afterEach(cleanup);

const seq: Sequence = {
  key: 'b2', kind: 'images', exemplarId: 'b2',
  items: [0, 1, 2].map(i => ({ key: `i${i}`, label: `A${i}`, url: `/${i}.jpg`, thumb: `/t${i}.jpg`,
    ...(i === 1 ? { note: 'Kaaned puudu' } : {}) })),
};

function renderModal(index = 1) {
  const onIndex = vi.fn();
  const onClose = vi.fn();
  render(
    <ExemplarImageModal title="T" sequence={seq} index={index} onIndex={onIndex} onClose={onClose}
      pageNumbers={{}} sign={u => u}
      noteProps={{
        canEdit: true, imageNotes: { i1: { note: 'Kaaned puudu' } }, pageComments: {},
        onSave: vi.fn(async () => ({ ok: true as const })), onDirtyChange: vi.fn(),
        guard: fn => fn(), saveRef: { current: null },
      }} />,
  );
  return { onIndex, onClose };
}

describe('ExemplarImageModal — märge (#888)', () => {
  it('märkusega pilt → kollane nupp ja täpp ribal', () => {
    renderModal();
    expect(screen.getByTestId('item-note-button').getAttribute('data-has-note')).toBe('true');
    expect(screen.getAllByTestId('note-dot')).toHaveLength(1);
  });

  it('tekstikastis nooled ja Escape ei vaheta pilti ega sulge vaaturit', () => {
    const { onIndex, onClose } = renderModal();
    fireEvent.click(screen.getByTestId('item-note-button'));
    fireEvent.click(screen.getByText('exemplarNote.edit'));
    const ta = screen.getByLabelText('exemplarNote.note');
    fireEvent.keyDown(ta, { key: 'ArrowRight' });
    fireEvent.keyDown(ta, { key: 'Escape' });
    expect(onIndex).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('väljaspool tekstikasti nool vahetab pilti', () => {
    const { onIndex } = renderModal();
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(onIndex).toHaveBeenCalledWith(2);
  });
});
