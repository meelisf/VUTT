/**
 * Lehe reakastid töölauale (#897). Kirje tagastatakse alles siis, kui SAMA URL-i
 * (mida `<img>` kasutab) räsi klapib kirje `image_sha256`-ga — teises sakis pööratud
 * pilt + uus tuvastus ei saa nii panna uusi kaste vanale pildile.
 */
import { useEffect, useState } from 'react';
import { getPageLineBoxes, type LineBoxEntry } from '../../services/lineBoxApi';
import { useAuthToken } from '../../contexts/authTokenContext';
import { sha256OfUrl } from './imageHash';

/** Pildi failinimi `page.image_url`-ist: viimane teelõik ilma päringustringita. */
export function imageFileFromUrl(url: string | undefined | null): string | undefined {
  if (!url) return undefined;
  const last = url.split(/[?#]/)[0].split('/').pop();
  if (!last) return undefined;
  try {
    return decodeURIComponent(last);
  } catch {
    return last;
  }
}

/**
 * `settled` = selle lehe päring on lõppenud. `settled && !entry` tähendab, et lehel
 * kehtivaid kaste ei ole (puudub, aegunud või pilt ei klapi) — lüliti annab sellest
 * märku, muidu jääks sisse lülitatud järgimine vaikselt tummaks.
 */
export interface LineBoxesState {
  entry: LineBoxEntry | null;
  settled: boolean;
}

export function useLineBoxes(
  workId: string | undefined,
  imageFile: string | undefined,
  imageSrc: string,
  active: boolean,
): LineBoxesState {
  const token = useAuthToken();
  const key = `${workId}\u0000${imageFile}\u0000${imageSrc}`;
  const [result, setResult] = useState<{ key: string; entry: LineBoxEntry | null } | null>(null);

  useEffect(() => {
    if (!active || !workId || !imageFile || !imageSrc || !token) return;
    let cancelled = false;
    (async () => {
      let entry: LineBoxEntry | null = null;
      try {
        const res = await getPageLineBoxes(workId, imageFile, token);
        if (res && !('stale' in res)) {
          const hash = await sha256OfUrl(imageSrc);
          if (hash === res.image_sha256) entry = res;
        }
      } catch {
        entry = null;
      }
      if (!cancelled) setResult({ key, entry });
    })();
    return () => { cancelled = true; };
  }, [active, workId, imageFile, imageSrc, token, key]);

  if (!active || result?.key !== key) return { entry: null, settled: false };
  return { entry: result.entry, settled: true };
}
