/**
 * Kutse- ja paroolitaaste kood lingist (D11-06, #921).
 *
 * Uus link kannab koodi FRAGMENDIS (`/set-password?lang=et#token=…`): fragment ei
 * jõua serveri ligipääsulogisse ega Referer'isse. Vana link (`?token=…`) töötab
 * üleminekul edasi. Pärast lugemist eemaldatakse kood aadressist (`cleanUrl`),
 * et see ei jääks brauseri ajalukku ega järjehoidjasse.
 */
export function extractSetPasswordToken(
  pathname: string, search: string, hash: string,
): { token: string; cleanUrl: string | null } {
  const fragment = new URLSearchParams(hash.replace(/^#/, ''));
  const query = new URLSearchParams(search);
  const token = (fragment.get('token') || query.get('token') || '').trim();
  if (!fragment.has('token') && !query.has('token')) return { token, cleanUrl: null };
  query.delete('token');
  const rest = query.toString();
  return { token, cleanUrl: `${pathname}${rest ? `?${rest}` : ''}` };
}
