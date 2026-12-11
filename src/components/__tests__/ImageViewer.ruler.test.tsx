/** @vitest-environment jsdom */
import { render, cleanup, fireEvent, screen } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
vi.mock('../../services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/apiClient')>()),
  apiGet: vi.fn().mockResolvedValue({ line_follow_enabled: false }),
}));

import ImageViewer from '../ImageViewer';
import { _resetRulerStore, getRuler } from '../ruler/rulerStore';

afterEach(() => { cleanup(); _resetRulerStore(); });

/** jsdom ei laadi pilte: anname mõõdud ja käivitame onLoad'i käsitsi. */
function loadImage(container: HTMLElement) {
  const img = container.querySelector('img')!;
  Object.defineProperty(img, 'naturalWidth', { value: 1000, configurable: true });
  Object.defineProperty(img, 'naturalHeight', { value: 1500, configurable: true });
  img.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 600, right: 400, bottom: 600 } as DOMRect);
  fireEvent.load(img);
  return img;
}

const rulerButton = () => screen.getByRole('button', { name: 'imageViewer.ruler' });

describe('ImageViewer — joonlaud (#897)', () => {
  it('lüliti näitab ja peidab joonlaua; vaikimisi väljas', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    expect(screen.queryByTestId('ruler')).toBeNull();
    fireEvent.click(rulerButton());
    expect(screen.getByTestId('ruler')).toBeTruthy();
    fireEvent.click(rulerButton());
    expect(screen.queryByTestId('ruler')).toBeNull();
  });

  it('joone lohistus nihutab joonlauda ja ei panoraami pilti', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    fireEvent.click(rulerButton());
    const before = getRuler('a.jpg')!;
    const wrapper = container.querySelector('.will-change-transform') as HTMLElement;
    const transformBefore = wrapper.style.transform;
    const line = screen.getByTestId('ruler-line');
    fireEvent.pointerDown(line, { clientY: before.y1 * 600 });
    fireEvent.mouseDown(line, { clientX: 10, clientY: before.y1 * 600 });
    fireEvent.pointerMove(window, { clientY: before.y1 * 600 + 60 });
    fireEvent.mouseMove(line.closest('.cursor-move')!, { clientX: 10, clientY: before.y1 * 600 + 60 });
    fireEvent.pointerUp(window);
    const after = getRuler('a.jpg')!;
    expect(after.y1 - before.y1).toBeCloseTo(0.1);
    expect(wrapper.style.transform).toBe(transformBefore);
  });

  it('otsa lohistus kallutab, teine ots jääb; topeltklõps võtab kalde maha', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    fireEvent.click(rulerButton());
    const start = getRuler('a.jpg')!;
    const right = screen.getByTestId('ruler-handle-right');
    fireEvent.pointerDown(right, { clientY: start.y2 * 600 });
    fireEvent.pointerMove(window, { clientY: start.y2 * 600 + 30 });
    fireEvent.pointerUp(window);
    const tilted = getRuler('a.jpg')!;
    expect(tilted.y1).toBeCloseTo(start.y1);
    expect(tilted.y2).toBeCloseTo(start.y2 + 0.05);
    fireEvent.doubleClick(right);
    const lv = getRuler('a.jpg')!;
    expect(lv.y1).toBeCloseTo(lv.y2);
  });

  it('Shift+klõps viib joone klõpsatud punkti läbi (kalle jääb), pilt ei liigu', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    fireEvent.click(rulerButton());
    const wrapper = container.querySelector('.will-change-transform') as HTMLElement;
    const transformBefore = wrapper.style.transform;
    const area = container.querySelector('.cursor-move')!;
    fireEvent.mouseDown(area, { shiftKey: true, clientX: 200, clientY: 300 });
    fireEvent.mouseMove(area, { clientX: 260, clientY: 360 });
    fireEvent.mouseUp(area);
    const r = getRuler('a.jpg')!;
    expect((r.y1 + r.y2) / 2).toBeCloseTo(0.5);
    expect(wrapper.style.transform).toBe(transformBefore);
  });

  it('klõps ilma Shiftita joonlauda ei liiguta', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    fireEvent.click(rulerButton());
    const before = getRuler('a.jpg')!;
    fireEvent.mouseDown(container.querySelector('.cursor-move')!, { clientX: 200, clientY: 300 });
    expect(getRuler('a.jpg')).toEqual(before);
  });

  it('vihje nurgas ja Shiftiga ristkursor ainult siis, kui joonlaud on sees', () => {
    const { container } = render(<ImageViewer src="/a.jpg" imageFile="a.jpg" />);
    loadImage(container);
    expect(screen.queryByText('imageViewer.rulerHint')).toBeNull();
    fireEvent.keyDown(window, { key: 'Shift', shiftKey: true });
    expect(container.querySelector('.cursor-crosshair')).toBeNull();
    fireEvent.click(rulerButton());
    expect(screen.getByText('imageViewer.rulerHint')).toBeTruthy();
    fireEvent.keyDown(window, { key: 'Shift', shiftKey: true });
    expect(container.querySelector('.cursor-crosshair')).not.toBeNull();
    fireEvent.keyUp(window, { key: 'Shift', shiftKey: false });
    expect(container.querySelector('.cursor-crosshair')).toBeNull();
  });

  it('kõrvutusvaates (juhitud) joonlauda ei ole', () => {
    render(<ImageViewer src="/a.jpg" imageFile="a.jpg" view={{ scale: 1, x: 0, y: 0 }} onViewChange={() => {}} />);
    expect(screen.queryByRole('button', { name: 'imageViewer.ruler' })).toBeNull();
  });
});
