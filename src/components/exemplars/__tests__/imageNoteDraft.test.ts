import { describe, it, expect, vi } from 'vitest';
import type { ExemplarImage, ExemplarManifest } from '../../../services/exemplarImagesService';
import { imageMetaOf, planImageMetaSave, runImageMetaSave } from '../imageNoteDraft';
import { ManifestConflictError as ConflictErr } from '../../../services/exemplarImagesService';

const img = (o: Partial<ExemplarImage> = {}): ExemplarImage => ({ id: 'a', source: { kind: 'photo' }, ...o });
const man = (images: ExemplarImage[], revision = 3): ExemplarManifest => ({ revision, images, imports: {} });

describe('planImageMetaSave (#888, väljapõhine võrdlus)', () => {
  it('ainult märge muudetud, teine muutis vahepeal silti → write, värske silt säilib', () => {
    const p = planImageMetaSave(man([img({ label: 'B silt' })]), 'a',
      { note: '', label: 'vana' }, { note: 'uus märge', label: 'vana' });
    expect(p).toEqual({ kind: 'write', revision: 3, images: [img({ label: 'B silt', note: 'uus märge' })] });
  });
  it('sama silt muudetud mõlemal → conflict', () => {
    const p = planImageMetaSave(man([img({ label: 'B' })]), 'a', { note: '', label: 'vana' }, { note: '', label: 'A' });
    expect(p).toEqual({ kind: 'conflict', fresh: { note: '', label: 'B' } });
  });
  it('sama märge muudetud mõlemal → conflict', () => {
    const p = planImageMetaSave(man([img({ note: 'B märge' })]), 'a', { note: 'vana', label: '' }, { note: 'A märge', label: '' });
    expect(p).toEqual({ kind: 'conflict', fresh: { note: 'B märge', label: '' } });
  });
  it('muudatuseta → noop', () => {
    expect(planImageMetaSave(man([img({ note: 'x' })]), 'a', { note: 'x', label: '' }, { note: ' x ', label: '' }))
      .toEqual({ kind: 'noop' });
  });
  it('pilt kustutati → gone', () => {
    expect(planImageMetaSave(man([img({ id: 'b' })]), 'a', { note: '', label: '' }, { note: 'x', label: '' }))
      .toEqual({ kind: 'gone' });
  });
  it('märke tühjendamine → note: "" (selgesõnaline kustutus)', () => {
    const p = planImageMetaSave(man([img({ note: 'x' })]), 'a', { note: 'x', label: '' }, { note: '', label: '' });
    expect(p.kind === 'write' && p.images[0].note).toBe('');
  });
  it('sildi tühjendamine → label võti ära', () => {
    const p = planImageMetaSave(man([img({ label: 'L' })]), 'a', { note: '', label: 'L' }, { note: '', label: '' });
    expect(p.kind === 'write' && 'label' in p.images[0]).toBe(false);
  });
  it('teised pildid jäävad värskest manifestist muutmata', () => {
    const other = img({ id: 'b', label: 'X', page: 's1' });
    const p = planImageMetaSave(man([img(), other]), 'a', { note: '', label: '' }, { note: 'n', label: '' });
    expect(p.kind === 'write' && p.images[1]).toEqual(other);
  });
  it('imageMetaOf: puuduv = tühi', () => {
    expect(imageMetaOf(img())).toEqual({ note: '', label: '' });
  });
});

describe('runImageMetaSave (#888)', () => {
  const ManifestConflictError = ConflictErr;

  it('write → patch värske revisjoniga, tulemus saved', async () => {
    const patch = vi.fn(async (_rev: number, images: ExemplarImage[]) => man(images, 4));
    const r = await runImageMetaSave({
      fetchFresh: async () => man([img()]), patch, imageId: 'a',
      base: { note: '', label: '' }, draft: { note: 'x', label: '' },
    });
    expect(patch).toHaveBeenCalledWith(3, [img({ note: 'x' })]);
    expect(r).toEqual({ kind: 'saved', manifest: man([img({ note: 'x' })], 4) });
  });

  it('409 teise välja muutusega → üks kordus e.current põhjal', async () => {
    const current = man([img({ label: 'B' })], 5);
    const patch = vi.fn()
      .mockRejectedValueOnce(new ManifestConflictError('m', current))
      .mockImplementationOnce(async (_rev: number, images: ExemplarImage[]) => man(images, 6));
    const r = await runImageMetaSave({
      fetchFresh: async () => man([img()]), patch, imageId: 'a',
      base: { note: '', label: '' }, draft: { note: 'x', label: '' },
    });
    expect(patch).toHaveBeenLastCalledWith(5, [img({ label: 'B', note: 'x' })]);
    expect(r.kind).toBe('saved');
  });

  it('409 sama välja muutusega → conflict, teist kirjutust ei ole', async () => {
    const current = man([img({ note: 'B' })], 5);
    const patch = vi.fn().mockRejectedValueOnce(new ManifestConflictError('m', current));
    const r = await runImageMetaSave({
      fetchFresh: async () => man([img()]), patch, imageId: 'a',
      base: { note: '', label: '' }, draft: { note: 'x', label: '' },
    });
    expect(patch).toHaveBeenCalledTimes(1);
    expect(r).toEqual({ kind: 'conflict', fresh: { note: 'B', label: '' }, manifest: current });
  });

  it('värske manifest juba erineb → conflict ilma kirjutuseta', async () => {
    const patch = vi.fn();
    const r = await runImageMetaSave({
      fetchFresh: async () => man([img({ note: 'B' })]), patch, imageId: 'a',
      base: { note: '', label: '' }, draft: { note: 'x', label: '' },
    });
    expect(patch).not.toHaveBeenCalled();
    expect(r.kind).toBe('conflict');
  });
});
