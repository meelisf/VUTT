import { describe, it, expect } from 'vitest';
import { decideMaterialTabs } from '../materialTabs';

const base = { tabParam: null, isExemplar: true, canEdit: false, materialCount: 0, observationCount: 0 };

describe('decideMaterialTabs (#696)', () => {
  it('lugeja, materjalita, vaatlustega → ainult Paber ja see on aktiivne', () => {
    expect(decideMaterialTabs({ ...base, observationCount: 2 }))
      .toEqual({ tabs: ['paper'], active: 'paper', dropParam: false });
  });
  it('lugeja, vaatlusteta, ?tab=paper → pildid ja param ära', () => {
    expect(decideMaterialTabs({ ...base, materialCount: 16, tabParam: 'paper' }))
      .toEqual({ tabs: ['images'], active: 'images', dropParam: true });
  });
  it('toimetaja, tühi → mõlemad vahekaardid, pildid aktiivne', () => {
    expect(decideMaterialTabs({ ...base, canEdit: true }))
      .toEqual({ tabs: ['images', 'paper'], active: 'images', dropParam: false });
  });
  it('„Teose lehed" rida → paberit pole, param ära', () => {
    expect(decideMaterialTabs({ ...base, isExemplar: false, materialCount: 5, tabParam: 'paper' }))
      .toEqual({ tabs: ['images'], active: 'images', dropParam: true });
  });
  it('lugeja, materjal + vaatlused, param puudub → pildid, mõlemad olemas', () => {
    expect(decideMaterialTabs({ ...base, materialCount: 5, observationCount: 3 }))
      .toEqual({ tabs: ['images', 'paper'], active: 'images', dropParam: false });
  });
  it('?tab=paper ja vaatlused olemas → paber', () => {
    expect(decideMaterialTabs({ ...base, materialCount: 5, observationCount: 3, tabParam: 'paper' }).active).toBe('paper');
  });
  it('toimetaja, materjalita, vaatlustega: ?tab=images avab pildid (ülevaatus I1)', () => {
    const d = decideMaterialTabs({ ...base, canEdit: true, observationCount: 2, tabParam: 'images' });
    expect(d.active).toBe('images');
    expect(decideMaterialTabs({ ...base, canEdit: true, observationCount: 2 }).active).toBe('paper');
  });
});
