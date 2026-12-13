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
