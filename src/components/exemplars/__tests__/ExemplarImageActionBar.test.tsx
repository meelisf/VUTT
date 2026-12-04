/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));

import ExemplarImageActionBar from '../ExemplarImageActionBar';

afterEach(cleanup);

function props(over: Partial<React.ComponentProps<typeof ExemplarImageActionBar>> = {}) {
  return {
    selectedCount: 0, onClearSelection: vi.fn(),
    moveTarget: '', setMoveTarget: vi.fn(), moveCanApply: false, moveHintText: null, onMove: vi.fn(),
    orderDirty: false, changedCount: 0, orderSaving: false, onOrderSave: vi.fn(), onOrderDiscard: vi.fn(),
    deleteConfirm: false, deleting: false, onDeleteClick: vi.fn(), onDeleteGo: vi.fn(), onDeleteCancel: vi.fn(),
    ...over,
  };
}

describe('ExemplarImageActionBar (#888)', () => {
  it('valiku ja mustandita riba puudub', () => {
    const { container } = render(<ExemplarImageActionBar {...props()} />);
    expect(container.firstChild).toBeNull();
  });

  it('valik: arv, „Liiguta" keelatud kui sihti ei saa rakendada', () => {
    render(<ExemplarImageActionBar {...props({ selectedCount: 2 })} />);
    expect(screen.getByText('exemplarImages.manage.selected:{"count":2}')).toBeTruthy();
    expect(screen.getByText('manage.move.button').closest('button')).toHaveProperty('disabled', true);
  });

  it('mustand: kustutus keelatud selgitusega, salvestus kutsub onOrderSave', () => {
    const p = props({ selectedCount: 1, orderDirty: true, changedCount: 3 });
    render(<ExemplarImageActionBar {...p} />);
    expect(screen.getByText('exemplarImages.manage.changedSummary:{"count":3}')).toBeTruthy();
    const del = screen.getByText('manage.bulkDelete.button').closest('button')!;
    expect(del.disabled).toBe(true);
    expect(del.getAttribute('title')).toBe('manage.bulkDelete.draftBlocked');
    fireEvent.click(screen.getByText('manage.reorderSave'));
    expect(p.onOrderSave).toHaveBeenCalled();
  });

  it('kustutuse kinnitusrida kutsub onDeleteGo', () => {
    const p = props({ selectedCount: 2, deleteConfirm: true });
    render(<ExemplarImageActionBar {...p} />);
    expect(screen.getByText('exemplarImages.manage.deleteConfirm:{"count":2}')).toBeTruthy();
    fireEvent.click(screen.getByTestId('image-delete-go'));
    expect(p.onDeleteGo).toHaveBeenCalled();
  });
});
