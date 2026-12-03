/**
 * Vesimärgi/paberi vaatlused (#696 etapp 3, ADR 0091): `_exemplars/{eid}/observations.json`.
 * 1. sammus ainult lugemine; kirjutab paber.ut.ee import serveri otspunkti kaudu.
 */
import { apiGet } from './apiClient';

export type ObservationKind = 'watermark' | 'unmarked';

export interface IphClass { code: string; label?: string }

export interface ObservationPaper {
  type?: string;
  quality?: string;
  mould?: string;
  edge?: string;
  sheet_size?: string;
  chain_lines?: string;
  laid_lines?: string;
  characterization?: string;
}

export interface Observation {
  id: string;
  kind: ObservationKind;
  locus?: string;
  iph?: IphClass[];
  description?: string;
  text?: string;
  placement?: string;
  paper?: ObservationPaper;
  comment?: string;
  source?: { kind: 'paber'; ref?: string; db_id: number; url?: string };
  added_by?: string;
  at?: string;
}

export interface ObservationsFile { revision: number; observations: Observation[] }

const auth = (token: string | null) => (token ? { token } : {});

export function fetchObservations(workId: string, eid: string, token: string | null): Promise<ObservationsFile> {
  return apiGet<ObservationsFile>(
    `/works/${encodeURIComponent(workId)}/exemplars/${encodeURIComponent(eid)}/observations`, auth(token));
}
