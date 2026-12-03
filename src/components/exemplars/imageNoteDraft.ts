/**
 * Pildi märke ja sildi salvestusplaan (#888, spets „Samaaegne märke muutmine" ja
 * „Väljapõhine võrdlus"). Puhas funktsioon: kutsuja laeb VÄRSKE manifesti ja kirjutab.
 *
 * Baas = avamisel nähtud väärtus IGA välja kohta eraldi. Saadetakse ainult kasutaja
 * muudetud väljad; muutmata väli tuleb värskest manifestist (teise kasutaja vahepealne
 * silt jääb alles). Konflikt ainult siis, kui MUUDETUD välja värske väärtus ≠ baas.
 */
import {
  ManifestConflictError, type ExemplarImage, type ExemplarManifest,
} from '../../services/exemplarImagesService';

export interface ImageMetaFields { note: string; label: string }

export type SavePlan =
  | { kind: 'noop' }
  | { kind: 'gone' }
  | { kind: 'conflict'; fresh: ImageMetaFields }
  | { kind: 'write'; revision: number; images: ExemplarImage[] };

const FIELDS: (keyof ImageMetaFields)[] = ['note', 'label'];

export function imageMetaOf(image: ExemplarImage): ImageMetaFields {
  return { note: image.note ?? '', label: image.label ?? '' };
}

export function planImageMetaSave(fresh: ExemplarManifest, imageId: string,
  base: ImageMetaFields, draft: ImageMetaFields): SavePlan {
  const changed = FIELDS.filter(f => draft[f].trim() !== base[f]);
  if (changed.length === 0) return { kind: 'noop' };
  const current = fresh.images.find(im => im.id === imageId);
  if (!current) return { kind: 'gone' };
  const now = imageMetaOf(current);
  if (changed.some(f => now[f] !== base[f])) return { kind: 'conflict', fresh: now };
  const images = fresh.images.map(im => {
    if (im.id !== imageId) return im;
    const out: ExemplarImage = { ...im };
    for (const f of changed) {
      const v = draft[f].trim();
      // Märge: tühi string = selgesõnaline kustutus (puuduv võti säilitaks). Silt: võti ära.
      if (f === 'note') out.note = v;
      else if (v) out.label = v;
      else delete out.label;
    }
    return out;
  });
  return { kind: 'write', revision: fresh.revision, images };
}

export type SaveOutcome =
  | { kind: 'saved'; manifest: ExemplarManifest }
  | { kind: 'noop' }
  | { kind: 'gone'; manifest: ExemplarManifest }
  | { kind: 'conflict'; fresh: ImageMetaFields; manifest: ExemplarManifest };

/**
 * Salvestusvoog: värske manifest → plaan → kirjutus. Revisjoni 409 (keegi kirjutas vahepeal)
 * → üks uus plaan vea kaasas olnud manifesti põhjal: teise välja muutus ei sega, sama välja
 * muutus annab võrdluse. Muud vead läbivad muutmata.
 */
export async function runImageMetaSave(args: {
  fetchFresh: () => Promise<ExemplarManifest>;
  patch: (revision: number, images: ExemplarImage[]) => Promise<ExemplarManifest>;
  imageId: string;
  base: ImageMetaFields;
  draft: ImageMetaFields;
}): Promise<SaveOutcome> {
  const { fetchFresh, patch, imageId, base, draft } = args;
  let manifest = await fetchFresh();
  for (let attempt = 0; ; attempt++) {
    const plan = planImageMetaSave(manifest, imageId, base, draft);
    if (plan.kind === 'noop') return { kind: 'noop' };
    if (plan.kind === 'gone') return { kind: 'gone', manifest };
    if (plan.kind === 'conflict') return { kind: 'conflict', fresh: plan.fresh, manifest };
    try {
      return { kind: 'saved', manifest: await patch(plan.revision, plan.images) };
    } catch (e) {
      if (!(e instanceof ManifestConflictError) || attempt > 0) throw e;
      manifest = e.current;
    }
  }
}
