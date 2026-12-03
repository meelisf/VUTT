import { describe, it, expect } from 'vitest';
import type { ExemplarImage, ExemplarManifest } from '../../../services/exemplarImagesService';
import { imageMetaOf, planImageMetaSave } from '../imageNoteDraft';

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
