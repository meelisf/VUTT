import { describe, it, expect, vi, afterEach } from 'vitest';
import { sha256OfUrl } from '../imageHash';

afterEach(() => vi.unstubAllGlobals());

describe('sha256OfUrl', () => {
  it('teadaolev puhver → teadaolev hex', async () => {
    const bytes = new TextEncoder().encode('abc');
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, arrayBuffer: async () => bytes.buffer })));
    expect(await sha256OfUrl('/x.jpg')).toBe(
      'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  });

  it('HTTP viga → viskab', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 404 })));
    await expect(sha256OfUrl('/x.jpg')).rejects.toThrow();
  });
});
