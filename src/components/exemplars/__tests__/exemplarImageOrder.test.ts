import { describe, it, expect, vi } from 'vitest';
import type { ExemplarImage, ExemplarManifest } from '../../../services/exemplarImagesService';
import { computeBlockMoveOrder } from '../../../utils/blockReorder';
import {
  applyOrder, buildOrderPatch, changedCount, deleteSequentially, reconcileOrder, toggleSelection, toVisible,
} from '../exemplarImageOrder';

const img = (id: string, extra: Partial<ExemplarImage> = {}): ExemplarImage => ({ id, source: { kind: 'photo' }, ...extra });
const man = (images: ExemplarImage[], revision = 5): ExemplarManifest => ({ revision, images, imports: {} });

describe('toggleSelection', () => {
  const order = ['a', 'b', 'c', 'd'];
  it('klõps lisab ja eemaldab', () => {
    const s1 = toggleSelection(new Set(), order, 'b', false, null);
    expect([...s1]).toEqual(['b']);
    expect([...toggleSelection(s1, order, 'b', false, 'b')]).toEqual([]);
  });
  it('Shift valib vahemiku ankrust', () => {
    expect([...toggleSelection(new Set(['a']), order, 'c', true, 'a')].sort()).toEqual(['a', 'b', 'c']);
  });
  it('Shift ilma ankruta = klõps', () => {
    expect([...toggleSelection(new Set(), order, 'c', true, null)]).toEqual(['c']);
  });
});

describe('järjekord', () => {
  it('changedCount loeb teisel kohal olevad', () => {
    expect(changedCount(['a', 'b', 'c'], ['b', 'a', 'c'])).toBe(2);
    expect(changedCount(['a', 'b'], ['a', 'b'])).toBe(0);
  });
  it('reconcileOrder: uued lõppu, kadunud ära', () => {
    expect(reconcileOrder(['c', 'a', 'b'], ['a', 'b', 'c', 'd'])).toEqual(['c', 'a', 'b', 'd']);
    expect(reconcileOrder(['c', 'a', 'b'], ['a', 'c'])).toEqual(['c', 'a']);
  });
  it('buildOrderPatch võtab väljad värskest manifestist', () => {
    const fresh = man([img('a', { label: 'A2' }), img('b'), img('c')]);
    expect(buildOrderPatch(fresh, ['c', 'a', 'b'])).toEqual([img('c'), img('a', { label: 'A2' }), img('b')]);
  });
  it('buildOrderPatch: ID-hulgad erinevad → null', () => {
    expect(buildOrderPatch(man([img('a'), img('b'), img('c')]), ['c', 'a'])).toBeNull();
    expect(buildOrderPatch(man([img('a'), img('b'), img('c'), img('d')]), ['c', 'a', 'b'])).toBeNull();
  });
  it('applyOrder', () => {
    const images = [img('a'), img('b'), img('c')];
    expect(applyOrder(images, null)).toBe(images);
    expect(applyOrder(images, ['c', 'a', 'b']).map(i => i.id)).toEqual(['c', 'a', 'b']);
    expect(applyOrder(images, ['c', 'a']).map(i => i.id)).toEqual(['c', 'a', 'b']);
  });
  it('computeBlockMoveOrder sobib pildi-ID-dega muutmata', () => {
    const r = computeBlockMoveOrder(toVisible(['a', 'b', 'c', 'd']), new Set(['a']), '3');
    expect(r.ok && r.order).toEqual(['b', 'c', 'a', 'd']);
  });
});

describe('deleteSequentially', () => {
  it('iga kutse eelmise vastuse revisjoniga', async () => {
    let rev = 3;
    const del = vi.fn(async () => man([], ++rev));
    const r = await deleteSequentially(['a', 'b', 'c'], 3, del);
    expect(del.mock.calls).toEqual([['a', 3], ['b', 4], ['c', 5]]);
    expect(r.deleted).toEqual(['a', 'b', 'c']);
    expect(r.manifest?.revision).toBe(6);
    expect(r.failed).toBeNull();
  });
  it('peatub esimesel tõrkel', async () => {
    const err = new Error('409');
    const del = vi.fn()
      .mockResolvedValueOnce(man([], 4))
      .mockRejectedValueOnce(err);
    const r = await deleteSequentially(['a', 'b', 'c'], 3, del);
    expect(del).toHaveBeenCalledTimes(2);
    expect(r.deleted).toEqual(['a']);
    expect(r.manifest?.revision).toBe(4);
    expect(r.failed).toEqual({ id: 'b', error: err });
  });
});
