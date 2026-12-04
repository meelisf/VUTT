/**
 * Pildi SHA-256 (hex) täpselt nendest baitidest, mida brauser URL-ilt saab (#897).
 * Ülevaatusvaade võrdleb seda kirje `image_sha256`-ga: kastid joonistatakse ainult
 * siis, kui need on tuvastatud SAMA pildi peale, mida kasutaja näeb.
 */
export async function sha256OfUrl(url: string): Promise<string> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`pildi laadimine ebaõnnestus: ${res.status}`);
  const digest = await crypto.subtle.digest('SHA-256', await res.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}
