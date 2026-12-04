/** @vitest-environment jsdom */
import { render, cleanup } from '@testing-library/react';
import { describe, it, expect, afterEach } from 'vitest';
import LineFollowOverlay from '../LineFollowOverlay';

afterEach(() => cleanup());

describe('LineFollowOverlay', () => {
  it('band=null → maski ega tumendust ei renderdata', () => {
    const { container } = render(<LineFollowOverlay band={null} rowNumber={null} />);
    expect(container.querySelector('mask')).toBeNull();
    expect(container.querySelector('[data-testid="line-follow-dim"]')).toBeNull();
  });

  it('band antud → mask, tumendus ja reanumbri silt', () => {
    const { container, getByText } = render(<LineFollowOverlay band={[0.1, 0.4, 0.9, 0.42]} rowNumber={7} />);
    expect(container.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 1 1');
    expect(container.querySelector('mask')).not.toBeNull();
    expect(container.querySelector('feGaussianBlur')).not.toBeNull();
    const dim = container.querySelector('[data-testid="line-follow-dim"]');
    expect(dim?.getAttribute('fill')).toBe('rgba(15,23,42,0.45)');
    expect(getByText('7')).toBeTruthy();
  });
});
