/**
 * Kas kasutajale on rea järgimine lubatud (`GET /account` → `line_follow_enabled`, #897).
 * Promise elab moodulitasandil tokeni kaupa: üks päring sessiooni kohta, mitte iga
 * vaataja mountiga. Väljalogimisel (token puudub) tühjendatakse; viga → false.
 */
import { useEffect, useState } from 'react';
import { FILE_API_URL } from '../../config';
import { apiGet } from '../../services/apiClient';
import { useAuthToken } from '../../contexts/authTokenContext';

const cache = new Map<string, Promise<boolean>>();

export function fetchLineFollowEnabled(token: string): Promise<boolean> {
  let p = cache.get(token);
  if (!p) {
    p = apiGet<{ line_follow_enabled?: boolean }>(`${FILE_API_URL}/account`, { token })
      .then(d => d?.line_follow_enabled === true)
      .catch(() => {
        // Viga ei jää vahemällu — järgmine mount proovib uuesti
        cache.delete(token);
        return false;
      });
    cache.set(token, p);
  }
  return p;
}

/** Testidele: moodulitasandi vahemälu tühjendus. */
export function resetLineFollowEnabledCache(): void {
  cache.clear();
}

export function useLineFollowEnabled(): boolean {
  const token = useAuthToken();
  const [result, setResult] = useState<{ token: string; value: boolean } | null>(null);

  useEffect(() => {
    if (!token) {
      cache.clear();
      return;
    }
    let cancelled = false;
    fetchLineFollowEnabled(token).then(value => {
      if (!cancelled) setResult({ token, value });
    });
    return () => { cancelled = true; };
  }, [token]);

  return !!token && result?.token === token && result.value;
}
