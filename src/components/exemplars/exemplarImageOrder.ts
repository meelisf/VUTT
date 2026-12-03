/**
 * Eksemplari piltide haldus ruudustikus (#888, 2. osa): valik, järjekorra mustand ja
 * järjestikune kustutus. Sama mudel mis teose halduses (`WorkManage`): ploki liigutus
 * käib `computeBlockMoveOrder` kaudu (pildi id = `filename`).
 *
 * Mustand hoiab AINULT pildi-ID-sid; salvestusel tulevad muud väljad VÄRSKEST manifestist,
 * et vahepeal muudetud silt või märge ei läheks vana koopiaga üle.
 */
import type { VisiblePage } from '../../utils/blockReorder';
import type { ExemplarImage, ExemplarManifest } from '../../services/exemplarImagesService';

/** Klõps / Shift+klõps (vahemik ankrust nähtavas järjekorras). */
export function toggleSelection(prev: Set<string>, order: string[], id: string, shift: boolean,
  anchor: string | null): Set<string> {
  const next = new Set(prev);
  const a = anchor === null ? -1 : order.indexOf(anchor);
  const i = order.indexOf(id);
  if (shift && a >= 0 && i >= 0) {
    const [lo, hi] = a < i ? [a, i] : [i, a];
    for (let k = lo; k <= hi; k++) next.add(order[k]);
  } else if (next.has(id)) {
    next.delete(id);
  } else {
    next.add(id);
  }
  return next;
}

export function toVisible(order: string[]): VisiblePage[] {
  return order.map((filename, i) => ({ filename, visiblePageNum: i + 1 }));
}

/** Mitu pilti on mustandis teisel positsioonil kui salvestatud järjekorras. */
export function changedCount(saved: string[], draft: string[]): number {
  return draft.filter((id, i) => saved[i] !== id).length;
}

/** Mustand uue manifesti peale: kadunud ID-d ära, uued lõppu serveri järjekorras. */
export function reconcileOrder(draft: string[], fresh: string[]): string[] {
  const have = new Set(fresh);
  const kept = draft.filter(id => have.has(id));
  const seen = new Set(kept);
  return [...kept, ...fresh.filter(id => !seen.has(id))];
}

/** Värske manifesti pildid mustandi järjekorras; ID-hulgad erinevad → null (keegi muutis). */
export function buildOrderPatch(fresh: ExemplarManifest, draft: string[]): ExemplarImage[] | null {
  const byId = new Map(fresh.images.map(im => [im.id, im]));
  if (draft.length !== byId.size || new Set(draft).size !== draft.length) return null;
  const out: ExemplarImage[] = [];
  for (const id of draft) {
    const im = byId.get(id);
    if (!im) return null;
    out.push(im);
  }
  return out;
}

/** Pildid mustandi järjekorras (ruudustiku kuvamiseks); mustandis puuduvad lõppu. */
export function applyOrder(images: ExemplarImage[], draft: string[] | null): ExemplarImage[] {
  if (!draft) return images;
  const byId = new Map(images.map(im => [im.id, im]));
  const ordered = draft.map(id => byId.get(id)).filter((im): im is ExemplarImage => !!im);
  const seen = new Set(draft);
  return [...ordered, ...images.filter(im => !seen.has(im.id))];
}

export type DeleteOutcome = {
  deleted: string[];
  manifest: ExemplarManifest | null;
  failed: { id: string; error: unknown } | null;
};

/** Järjest: iga kutse eelmise vastuse revisjoniga; esimese tõrke järel peatub. */
export async function deleteSequentially(ids: string[], revision: number,
  del: (id: string, revision: number) => Promise<ExemplarManifest>): Promise<DeleteOutcome> {
  const deleted: string[] = [];
  let manifest: ExemplarManifest | null = null;
  let rev = revision;
  for (const id of ids) {
    try {
      manifest = await del(id, rev);
    } catch (error) {
      return { deleted, manifest, failed: { id, error } };
    }
    deleted.push(id);
    rev = manifest.revision;
  }
  return { deleted, manifest, failed: null };
}
