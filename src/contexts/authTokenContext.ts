/**
 * Sessioonitoken kergena kontekstina (#897). `UserProvider` annab väärtuse;
 * väljaspool providerit → null. Eraldi moodul, et väikesed komponendid (nt
 * ImageViewer) ei tõmbaks `UserContext`-i kaudu kaasa i18n-i ja Meili konteksti.
 */
import { createContext } from 'react';

export const AuthTokenContext = createContext<string | null>(null);
