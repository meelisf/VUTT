// src/services/metadataProposalsApi.ts
/**
 * Agendi teose metaandmete ettepanekud (#935, ADR 0094). Agendi õigusega toimetaja (#869).
 * Rea olek (`review_state`) arvutab server elava seisu vastu — klient ainult kuvab.
 * `current` ja `proposed` on serveri projektsioon (`fields_view`), mitte toores `_metadata.json`.
 */
import { FILE_API_URL } from '../config';
import { apiGet, apiPost } from './apiClient';

export type MetadataField =
  'title' | 'dating' | 'location' | 'publisher' | 'genre' | 'languages' | 'type' | 'creators';

export type MetadataReviewState = 'pending' | 'stale' | 'expired' | 'accepted' | 'rejected';

export type MetadataSource =
  | { kind: 'ester'; ref: string; quote?: string }
  | { kind: 'page'; page: number; quote: string };

export interface EntityView { id: string | null; label: string | null }
export interface CreatorView { id: string | null; name: string | null; role: string | null }

export interface MetadataProposalRow {
  index: number;
  op: 'set' | 'flag';
  field: MetadataField | '*';
  sources: MetadataSource[];
  note?: string | null;
  status: 'pending' | 'accepted' | 'rejected';
  review_state: MetadataReviewState;
  /** Ainult `set`-real: välja praegune ja pakutud väärtus samas vaates. */
  current?: unknown;
  proposed?: unknown;
}

export interface MetadataProposal {
  proposal_id: string;
  username: string;
  created_at: number;
  expires_at: number;
  note?: string | null;
  rows: MetadataProposalRow[];
}

const base = (workId: string) => `${FILE_API_URL}/works/${encodeURIComponent(workId)}/metadata-proposals`;

export const listMetadataProposals = (workId: string, token: string) =>
  apiGet<MetadataProposal[]>(base(workId), { token, timeout: 15000 });

export const decideMetadataProposals = (
  workId: string, items: { proposal_id: string; index: number }[], action: 'accept' | 'reject', token: string,
) => apiPost<{ accepted: number; rejected: number; updated: boolean; git_committed?: boolean }>(
  `${base(workId)}/decide`, { items, action }, { token, timeout: 30000 });
