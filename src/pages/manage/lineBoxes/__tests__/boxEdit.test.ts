import { describe, it, expect } from 'vitest';
import { MIN_SIZE, moveCorner, pickRowAt, type Box } from '../boxEdit';

describe('moveCorner', () => {
  const b: Box = [0.2, 0.2, 0.6, 0.3];
  it('tl liigutab ainult vasakut ülanurka', () => {
    expect(moveCorner(b, 'tl', 0.1, 0.15)).toEqual([0.1, 0.15, 0.6, 0.3]);
  });
  it('br liigutab ainult paremat alanurka', () => {
    expect(moveCorner(b, 'br', 0.9, 0.35)).toEqual([0.2, 0.2, 0.9, 0.35]);
  });
  it('nurk ei ületa vastasnurka ega pildi serva', () => {
    const r = moveCorner(b, 'tl', 0.8, 0.9);
    expect(r[0]).toBeCloseTo(0.6 - MIN_SIZE);
    expect(r[1]).toBeCloseTo(0.3 - MIN_SIZE);
    expect(moveCorner(b, 'br', 1.5, -1)).toEqual([0.2, 0.2, 1, 0.2 + MIN_SIZE]);
  });
});

describe('pickRowAt', () => {
  const boxes: (Box | null)[] = [[0, 0, 1, 1], null, [0.1, 0.1, 0.5, 0.2], [0.1, 0.1, 0.9, 0.3]];
  it('valib punkti sisaldavatest väikseima', () => {
    expect(pickRowAt(boxes, 0.2, 0.15, null)).toBe(2);
  });
  it('korduv klõps käib kattuvad kastid läbi', () => {
    expect(pickRowAt(boxes, 0.2, 0.15, 2)).toBe(3);
    expect(pickRowAt(boxes, 0.2, 0.15, 3)).toBe(0);
    expect(pickRowAt(boxes, 0.2, 0.15, 0)).toBe(2);
  });
  it('tühi koht → null', () => {
    expect(pickRowAt([[0.1, 0.1, 0.2, 0.2]], 0.5, 0.5, 0)).toBeNull();
  });
});
