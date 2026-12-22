/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup, within, act } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => () => {} }));
const viewers = vi.hoisted(() => ({ emit: {} as Record<string, (v: unknown) => void> }));
vi.mock('../../ImageViewer', () => ({
  default: ({ src, view, onViewChange }: { src: string; view?: unknown; onViewChange?: (v: unknown) => void }) => {
    if (onViewChange) viewers.emit[src] = onViewChange;
    return <img data-testid="viewer" data-controlled={view ? 'yes' : 'no'} data-view={JSON.stringify(view ?? null)} src={src} />;
  },
}));

import ExemplarCompareModal from '../ExemplarCompareModal';
import { PAGES_KEY, type Sequence } from '../exemplarSequences';

const pages = (n: number, ownerAt?: number): Sequence => ({
  key: PAGES_KEY, kind: 'pages',
  items: Array.from({ length: n }, (_, i) => ({
    key: `s${i + 1}`, stem: `s${i + 1}`, label: String(i + 1), url: `/p${i + 1}.jpg`, thumb: `/t${i + 1}.jpg`,
    ...(ownerAt === i ? { ownerNote: 'Riga LUAB' } : {}),
  })),
});
const images = (key: string, n: number, pairAt?: [number, string]): Sequence => ({
  key, kind: 'images', exemplarId: key,
  items: Array.from({ length: n }, (_, i) => ({
    key: `${key}-i${i}`, label: `A${i}`, url: `/${key}/${i}.jpg`, thumb: `/${key}/t${i}.jpg`,
    ...(pairAt && pairAt[0] === i ? { pairStem: pairAt[1] } : {}),
  })),
});

afterEach(cleanup);

function renderModal(over: Partial<React.ComponentProps<typeof ExemplarCompareModal>> = {}) {
  const onChange = vi.fn();
  const onSavePair = vi.fn(async () => {});
  const sequences = over.sequences ?? [pages(8), images('b2', 6), images('c3', 0)];
  render(
    <ExemplarCompareModal title="Teos" sequences={sequences}
      seqLabel={k => ({ main: k === PAGES_KEY ? 'Teose lehed' : k })}
      left={{ seq: 'b2', index: 2 }} right={{ seq: PAGES_KEY, index: 2 }}
      onChange={onChange} canEdit onSavePair={onSavePair} onClose={() => {}} {...over} />,
  );
  return { onChange, onSavePair };
}

describe('ExemplarCompareModal', () => {
  it('1. lukus: → liigutab mõlemat', () => {
    const { onChange } = renderModal();
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(onChange).toHaveBeenCalledWith({ seq: 'b2', index: 3 }, { seq: PAGES_KEY, index: 3 });
  });

  it('2. lukus, vasak viimasel: → ei liiguta kumbagi', () => {
    const { onChange } = renderModal({ left: { seq: 'b2', index: 5 } });
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(onChange).not.toHaveBeenCalled();
  });

  it('3. lukk lahti: parema poole › liigutab ainult paremat', () => {
    const { onChange } = renderModal();
    fireEvent.click(screen.getByTestId('compare-lock'));
    fireEvent.click(within(screen.getByTestId('compare-side-right')).getByLabelText('exemplarImages.compare.next'));
    expect(onChange).toHaveBeenCalledWith({ seq: 'b2', index: 2 }, { seq: PAGES_KEY, index: 3 });
  });

  it('4. „Salvesta paar" nähtav ja kutsub onSavePair', () => {
    const { onSavePair } = renderModal();
    const btn = screen.getByText(/compare\.savePair/);
    fireEvent.click(btn);
    expect(onSavePair).toHaveBeenCalledWith('b2', 'b2-i2', 's3');
  });

  it('4b. paar juba salvestatud: nupp peidetud, märge „paar salvestatud"', () => {
    renderModal({ sequences: [pages(8), images('b2', 6, [2, 's3'])] });
    expect(screen.queryByText(/compare\.savePair/)).toBeNull();
    expect(screen.getByText('compare.pairSaved')).toBeTruthy();
  });

  it('pildi paar erineb teise poole lehest → kollane märk „paar: lk N"', () => {
    renderModal({ sequences: [pages(8), images('b2', 6, [2, 's7'])] });
    expect(screen.getByText(/compare\.pairElsewhere/).textContent).toContain('"n":7');
  });

  it('5. kaks pildijada: „Salvesta paar" puudub; canEdit=false: puudub', () => {
    renderModal({ sequences: [pages(8), images('b2', 6), images('c3', 4)], right: { seq: 'c3', index: 2 } });
    expect(screen.queryByText(/compare\.savePair/)).toBeNull();
    cleanup();
    renderModal({ canEdit: false });
    expect(screen.queryByText(/compare\.savePair/)).toBeNull();
  });

  it('6. erandleht paremal: päises ownerNote', () => {
    renderModal({ sequences: [pages(8, 2), images('b2', 6)] });
    expect(within(screen.getByTestId('compare-side-right')).getByText(/Riga LUAB/)).toBeTruthy();
  });

  it('6b. iga teose lehe juures on eksemplar; menüüs teose lehtede juures alust ei ole', () => {
    renderModal({
      sequences: [pages(8), images('b2', 6)],
      seqLabel: k => (k === PAGES_KEY ? { main: 'Teose lehed', sub: 'KK' } : { main: k, sub: '6 pilti' }),
    });
    const right = within(screen.getByTestId('compare-side-right'));
    expect(right.getByTestId('page-origin').textContent).toBe('KK');
    expect(right.getByText('Teose lehed')).toBeTruthy();
    expect(right.getByText('b2 · 6 pilti')).toBeTruthy();
    expect(within(screen.getByTestId('compare-side-left')).queryByTestId('page-origin')).toBeNull();
  });

  it('6c. kohakuti seadmata hoiatus ainult siis, kui ühtki paari pole', () => {
    renderModal();
    expect(screen.getByTestId('compare-unaligned')).toBeTruthy();
    cleanup();
    renderModal({ sequences: [pages(8), images('b2', 6, [0, 's1'])] });
    expect(screen.queryByTestId('compare-unaligned')).toBeNull();
  });

  it('7. tühi jada on menüüs disabled', () => {
    renderModal();
    const select = within(screen.getByTestId('compare-side-left')).getByRole('combobox');
    const opt = within(select).getByText('c3') as HTMLOptionElement;
    expect(opt.disabled).toBe(true);
  });

  it('jada vahetus menüüst → onChange indeksiga 0', () => {
    const { onChange } = renderModal({ sequences: [pages(8), images('b2', 6), images('c3', 4)] });
    fireEvent.change(within(screen.getByTestId('compare-side-left')).getByRole('combobox'), { target: { value: 'c3' } });
    expect(onChange).toHaveBeenCalledWith({ seq: 'c3', index: 0 }, { seq: PAGES_KEY, index: 2 });
  });

  it('8. „suurendus koos" maha → liugur disabled, vaatur juhtimata', () => {
    renderModal();
    const slider = screen.getByLabelText('compare.zoomLevel') as HTMLInputElement;
    expect(slider.disabled).toBe(false);
    expect(screen.getAllByTestId('viewer')[0].getAttribute('data-controlled')).toBe('yes');
    fireEvent.click(screen.getByLabelText('compare.zoomTogether'));
    expect((screen.getByLabelText('compare.zoomLevel') as HTMLInputElement).disabled).toBe(true);
    expect(screen.getAllByTestId('viewer')[0].getAttribute('data-controlled')).toBe('no');
  });
});

describe('ExemplarCompareModal — märkmed (#888)', () => {
  const noteProps = (over = {}) => ({
    canEdit: false,
    imageNotes: { 'b2-i2': { note: 'Lk 5 puudu' } } as Record<string, { note?: string; label?: string }>,
    pageComments: { s3: [{ id: 'c', text: 'kommentaar', author: 'A', created_at: '2026-12-03' }] },
    onSave: vi.fn(async () => ({ ok: true as const })),
    registerDraft: vi.fn(),
    guard: (fn: () => void) => fn(),
    
    ...over,
  });
  const seqsWithMarks = (): Sequence[] => {
    const p = pages(8);
    p.items[2] = { ...p.items[2], commentCount: 1 };
    const b = images('b2', 6);
    b.items[2] = { ...b.items[2], note: 'Lk 5 puudu' };
    return [p, b];
  };

  it('pildipoolel märkusega pilt → kollane nupp; lehepoolel kommentaarid', () => {
    renderModal({ sequences: seqsWithMarks(), noteProps: noteProps() });
    const l = within(screen.getByTestId('compare-side-left')).getByTestId('item-note-button');
    expect(l.getAttribute('data-has-note')).toBe('true');
    const r = within(screen.getByTestId('compare-side-right')).getByTestId('item-note-button');
    expect(r.textContent).toContain('exemplarNote.pageComments');
  });

  it('pisipildiribal täpp märkusega pildil ja kommentaaridega lehel', () => {
    renderModal({ sequences: seqsWithMarks(), noteProps: noteProps() });
    expect(within(screen.getByTestId('compare-side-left')).getAllByTestId('note-dot')).toHaveLength(1);
    expect(within(screen.getByTestId('compare-side-right')).getAllByTestId('note-dot')).toHaveLength(1);
  });

  it('„Kopeeri link" on ikoonnupp ilma nähtava tekstita', () => {
    renderModal({ shareUrl: 'https://x/y' });
    const b = screen.getByTestId('copy-link');
    expect(b.textContent).toBe('');
    expect(b.getAttribute('aria-label')).toBe('exemplarPage.copyLink');
  });

  it('Escape sulgeb ka siis, kui fookus on suumi juhtelemendil (#888 ülevaatus)', () => {
    const onClose = vi.fn();
    renderModal({ onClose });
    const slider = screen.getByLabelText('compare.zoomLevel');
    fireEvent.keyDown(slider, { key: 'Escape' });
    expect(onClose).toHaveBeenCalled();
  });
});

describe('ExemplarCompareModal — ühe poole eraldi nihe Ctrl-iga', () => {
  // vasak = b2 pilt 2 (/b2/2.jpg), parem = teose leht 3 (/p3.jpg)
  const viewOf = (side: 'left' | 'right') =>
    JSON.parse(within(screen.getByTestId(`compare-side-${side}`)).getByTestId('viewer').getAttribute('data-view')!);
  const emit = (src: string, v: object) => act(() => { viewers.emit[src](v); });
  const ctrl = (down: boolean) => fireEvent.keyDown(window, { key: 'Control', ctrlKey: down });
  const ctrlUp = () => fireEvent.keyUp(window, { key: 'Control', ctrlKey: false });

  it('ilma Ctrl-ita liiguvad mõlemad koos', () => {
    renderModal();
    emit('/b2/2.jpg', { scale: 2, x: 0.1, y: 0 });
    expect(viewOf('left')).toEqual({ scale: 2, x: 0.1, y: 0 });
    expect(viewOf('right')).toEqual({ scale: 2, x: 0.1, y: 0 });
  });

  it('Ctrl-iga nihkub ja suureneb ainult see pool; hiljem liigub nihe ühise vaatega kaasa', () => {
    renderModal();
    ctrl(true);
    emit('/b2/2.jpg', { scale: 2, x: 0.1, y: 0 });
    ctrlUp();
    expect(viewOf('left')).toEqual({ scale: 2, x: 0.1, y: 0 });
    expect(viewOf('right')).toEqual({ scale: 1, x: 0, y: 0 });
    emit('/p3.jpg', { scale: 1.5, x: 0.2, y: 0 });
    expect(viewOf('right')).toEqual({ scale: 1.5, x: 0.2, y: 0 });
    const l = viewOf('left');
    expect(l.scale).toBeCloseTo(3);
    expect(l.x).toBeCloseTo(0.3);
  });

  it('„Joonda uuesti" ilmub nihke korral ja lähtestab selle', () => {
    renderModal();
    expect(screen.queryByText('compare.realign')).toBeNull();
    ctrl(true);
    emit('/b2/2.jpg', { scale: 2, x: 0.1, y: 0 });
    ctrlUp();
    fireEvent.click(screen.getByText('compare.realign'));
    expect(viewOf('left')).toEqual(viewOf('right'));
    expect(screen.queryByText('compare.realign')).toBeNull();
  });

  it('„suurendus koos" mahavõtmine lähtestab nihke', () => {
    renderModal();
    ctrl(true);
    emit('/b2/2.jpg', { scale: 2, x: 0.1, y: 0 });
    ctrlUp();
    const box = screen.getByLabelText('compare.zoomTogether');
    fireEvent.click(box);
    fireEvent.click(box);
    expect(viewOf('left')).toEqual(viewOf('right'));
  });

  it('Ctrl+ratas kõrvutuse peal ei suurenda brauseri lehte', () => {
    renderModal();
    const target = within(screen.getByTestId('compare-side-left')).getByTestId('viewer');
    const ev = new WheelEvent('wheel', { deltaY: -100, ctrlKey: true, bubbles: true, cancelable: true });
    target.dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(true);
  });
});
