/** @vitest-environment jsdom */
/**
 * Ootel pööre/poolitus kaardil (#431 etapp 3): eelvaade, mitte faili muutus.
 */
import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import PageCard from '../PageCard';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string) => k, i18n: { language: 'et' } }),
}));
vi.mock('../../../contexts/UserContext', () => ({ useUser: () => ({ authToken: 't' }) }));
// Pilet (#764) on kohe olemas — päringut testis ei tehta.
vi.mock('../../../hooks/useAdminImageTicket', () => ({ useAdminImageTicket: () => ({ exp: 99, sig: 'abc' }) }));
vi.mock('../../../contexts/ImageTokenContext', async (orig) => ({
  ...(await orig<typeof import('../../../contexts/ImageTokenContext')>()),
  useImageTokenFetcher: () => () => Promise.resolve(null),
}));

const base = {
  workId: 'w1', filename: 'a.jpg', imageName: 'a.jpg', visiblePageNum: 1, status: 'Toores',
  hasText: true, isSelected: false, isChanged: false, thumbCacheBust: 0,
  onToggle: vi.fn(), onEdit: vi.fn(), splitX: 0.5,
};

describe('PageCard ootel toimingud', () => {
  it('ilma ootel toiminguta märki ega joont ei ole', () => {
    render(<PageCard {...base} />);
    expect(screen.queryByTestId('pending-op-badge')).toBeNull();
    expect(screen.queryByTestId('pending-split-line')).toBeNull();
  });

  it('poolitus näitab joont ja märki', () => {
    render(<PageCard {...base} pendingOp={{ rotate: 0, split: true }} />);
    expect(screen.getByTestId('pending-split-line')).toBeTruthy();
    expect(screen.getByTestId('pending-op-badge').textContent).toContain('manage.pageOps.badgeSplit');
  });

  it('90° pööre: pilt pööratud ja skaleeritud, joont ei näidata', () => {
    const { container } = render(<PageCard {...base} pendingOp={{ rotate: 90, split: true }} />);
    const img = container.querySelector('img') as HTMLImageElement;
    expect(img.style.transform).toBe('rotate(90deg) scale(0.75)');
    expect(screen.queryByTestId('pending-split-line')).toBeNull();
    expect(screen.getByTestId('pending-op-badge').textContent).toContain('90°');
  });
});

describe('PageCard kärbe (ADR 0061)', () => {
  it('üks redaktorinupp (ADR 0085)', () => {
    const onEdit = vi.fn();
    render(<PageCard {...base} onEdit={onEdit} />);
    screen.getByTestId('card-open-editor').click();
    expect(onEdit).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('card-open-split')).toBeNull();
  });

  it('ootel kärbe: märk ja serveri eelvaade (CSS-pööret pole)', () => {
    const { container } = render(<PageCard {...base} pendingOp={{ rotate: 90, split: false, adjust: { angle: 0, crop: { x: 0, y: 0, w: 1, h: 0.5 }, quad: null } }} />);
    expect(screen.getByTestId('pending-op-badge').textContent).toContain('manage.pageOps.badgeCrop');
    const img = container.querySelector('img')!;
    expect(img.getAttribute('src')).toContain('/page-image/a.jpg/preview?');
    expect(img.style.transform).toBe('');
  });
});

describe('PageCard esiletõst (ADR 0074)', () => {
  it('isHighlighted märgib äsja lisatud lehe', () => {
    const { rerender } = render(<PageCard {...base} />);
    expect(screen.queryByTestId('page-card-new')).toBeNull();
    rerender(<PageCard {...base} isHighlighted />);
    expect(screen.getByTestId('page-card-new')).toBeTruthy();
  });
});

describe('PageCard reakastide märk (#897)', () => {
  it('missing või puudub → märki ei ole', () => {
    const { rerender } = render(<PageCard {...base} />);
    expect(screen.queryByTestId('page-card-line-boxes')).toBeNull();
    rerender(<PageCard {...base} lineBoxState="missing" />);
    expect(screen.queryByTestId('page-card-line-boxes')).toBeNull();
  });

  it('olek → märk oleku tiitliga', () => {
    render(<PageCard {...base} lineBoxState="stale" />);
    expect(screen.getByTestId('page-card-line-boxes').getAttribute('title')).toBe('manage.lineBoxes.badge.stale');
  });
});
