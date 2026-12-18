// src/pages/manage/metadata/MetadataProposalsTab.tsx
/**
 * Teose halduse vahekaart „Metaandmed" (#935, ADR 0094): agendi metaandmete
 * ettepanekud. Agendi õigusega toimetaja (#869).
 *
 * Rida on kas välja muudatus (`set`) või kahtlus (`flag`). Otsus käib rea kaupa;
 * valitud read lähevad ühe päringuga = üks commit, valimata read jäävad ootele.
 * Kogu teose kahtlus (`flag "*"`) on ettepaneku kohal hoiatusena: see võib tähendada,
 * et viga on piltides, mitte metaandmetes (ADR 0094 p 5). Rea oleku arvutab server.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ExternalLink, Loader2 } from 'lucide-react';
import { useNotify } from '../../../contexts/FeedbackContext';
import { apiErrorMessage } from '../../../services/apiClient';
import { esterRecordUrl } from '../../../services/exemplarProposalsApi';
import {
  decideMetadataProposals, listMetadataProposals,
  type CreatorView, type EntityView, type MetadataProposal, type MetadataProposalRow,
  type MetadataSource,
} from '../../../services/metadataProposalsApi';
import { datingText, type WorkDating } from '../../../utils/workDating';

interface Props {
  workId: string;
  token: string | null;
  onChanged?: () => void;
}

type Pick = { proposal_id: string; index: number };
const keyOf = (p: Pick) => `${p.proposal_id}:${p.index}`;

/** Sama tuletus nagu serveri `dating_updates`: algus- ja lõpuaasta keskmine (täisarv). */
const datingYear = (d: WorkDating): number => {
  const start = Number(d.start.split('-')[0]);
  const end = Number((d.end ?? d.start).split('-')[0]);
  return Math.floor((start + end) / 2);
};

const MetadataProposalsTab: React.FC<Props> = ({ workId, token, onChanged }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const notify = useNotify();
  const [proposals, setProposals] = useState<MetadataProposal[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  // Mis parasjagu käib (kinnitus kirjutab + commitib, tagasilükkamine ainult märgib).
  const [working, setWorking] = useState<'accept' | 'reject' | null>(null);

  // Laadimine sõltub ainult teosest ja tokenist (vt ExemplarProposalsTab).
  const feedback = useRef({ t, notify });
  feedback.current = { t, notify };

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setProposals(await listMetadataProposals(workId, token));
    } catch (e) {
      const { t: tr, notify: say } = feedback.current;
      say(apiErrorMessage(e, tr('manage.metadataProposals.loadError')), 'error');
      setProposals([]);
    }
  }, [workId, token]);

  useEffect(() => { void load(); }, [load]);

  const decide = async (picks: Pick[], action: 'accept' | 'reject') => {
    if (!token || picks.length === 0) return;
    setBusy(true);
    setWorking(action);
    try {
      const res = await decideMetadataProposals(workId, picks, action, token);
      if (res.git_committed === false) notify(t('manage.metadataProposals.notCommitted'), 'warning');
      // Fail ja commit on valmis, otsinguindeks uueneb taustal (Meili sünk on asünkroonne).
      else if (res.updated) notify(t('manage.metadataProposals.acceptedIndexing'), 'success');
      else notify(t(action === 'accept' ? 'manage.metadataProposals.accepted' : 'manage.metadataProposals.rejected'),
        'success');
      setSelected(new Set());
      onChanged?.();
    } catch (e) {
      notify(apiErrorMessage(e, (e as Error)?.message || t('manage.metadataProposals.decideError')), 'error');
    } finally {
      // Ka vea järel: väli võis vahepeal muutuda (409 stale). Ooteolek kestab värske loendini,
      // muidu näeks kasutaja hetkeks vana olekuga ridu.
      await load();
      setBusy(false);
      setWorking(null);
    }
  };

  // Võtmed sõnasõnaliselt — i18n valvur otsib neid lähtekoodist.
  const fieldLabel: Record<string, string> = {
    title: t('manage.metadataProposals.fields.title'),
    dating: t('manage.metadataProposals.fields.dating'),
    location: t('manage.metadataProposals.fields.location'),
    publisher: t('manage.metadataProposals.fields.publisher'),
    genre: t('manage.metadataProposals.fields.genre'),
    languages: t('manage.metadataProposals.fields.languages'),
    type: t('manage.metadataProposals.fields.type'),
    creators: t('manage.metadataProposals.fields.creators'),
    '*': t('manage.metadataProposals.wholeWork'),
  };
  const typeLabel: Record<string, string> = {
    Q1261026: t('manage.metadataProposals.types.Q1261026'),
    Q87167: t('manage.metadataProposals.types.Q87167'),
  };

  const entity = (e: EntityView | null) => (e ? [e.label, e.id && `(${e.id})`].filter(Boolean).join(' ') : '—');

  const renderValue = (field: string, value: unknown): React.ReactNode => {
    if (value == null || value === '' || (Array.isArray(value) && value.length === 0)) return '—';
    switch (field) {
      case 'dating': {
        const d = value as WorkDating;
        return <>{datingText(d)}{d.approximate && ' ca'}
          <span className="ml-1 text-xs text-gray-400">({t('manage.metadataProposals.derivedYear', { year: datingYear(d) })})</span></>;
      }
      case 'location': case 'publisher': return entity(value as EntityView);
      case 'genre': return (value as EntityView[]).map(entity).join('; ');
      case 'languages': return (value as string[]).join(', ');
      case 'type': return typeLabel[value as string] ?? String(value);
      case 'creators':
        return (value as CreatorView[]).map((c, i) => (
          <div key={i}>{c.name ?? c.id} <span className="text-xs text-gray-500">({c.role})</span></div>));
      default: return String(value);
    }
  };

  const renderSource = (s: MetadataSource, i: number) => (
    <div key={i} className="mb-1">
      {s.kind === 'ester' ? (
        <a href={esterRecordUrl(s.ref)} target="_blank" rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary-700 hover:underline text-xs">
          <ExternalLink size={11} />ESTER {s.ref}
        </a>
      ) : (
        <a href={`/work/${encodeURIComponent(workId)}/${s.page}`} target="_blank" rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary-700 hover:underline text-xs">
          <ExternalLink size={11} />{t('manage.metadataProposals.page', { page: s.page })}
        </a>
      )}
      {s.quote && <blockquote className="text-xs text-gray-600 italic whitespace-pre-wrap">{s.quote}</blockquote>}
    </div>
  );

  if (proposals === null) return <p className="text-sm text-gray-500">…</p>;
  if (proposals.length === 0) return <p className="text-sm text-gray-500">{t('manage.metadataProposals.none')}</p>;

  const pendingPicks = proposals.flatMap(p => p.rows.filter(r => r.review_state === 'pending')
    .map(r => ({ proposal_id: p.proposal_id, index: r.index })));
  const chosen = pendingPicks.filter(p => selected.has(keyOf(p)));

  const toggle = (p: Pick) => setSelected(prev => {
    const next = new Set(prev);
    if (next.has(keyOf(p))) next.delete(keyOf(p)); else next.add(keyOf(p));
    return next;
  });

  const isWorkFlag = (r: MetadataProposalRow) => r.op === 'flag' && r.field === '*';

  return (
    <div className="bg-white rounded-xl border border-gray-200 shadow-sm mb-6 p-4 space-y-4" data-testid="metadata-proposals">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-semibold text-gray-800">{t('manage.metadataProposals.title')}</h2>
        <p className="text-xs text-gray-500 flex-1">{t('manage.metadataProposals.help')}</p>
        {working && (
          <span role="status" className="inline-flex items-center gap-1.5 text-xs text-amber-800" data-testid="decide-status">
            <Loader2 size={13} className="animate-spin" />
            {working === 'accept' ? t('manage.metadataProposals.saving') : t('manage.metadataProposals.savingDecision')}
          </span>
        )}
        <button type="button" disabled={busy || chosen.length === 0} onClick={() => void decide(chosen, 'accept')}
          className="px-3 py-1.5 rounded text-sm font-medium bg-amber-600 text-white hover:bg-amber-700 disabled:opacity-50">
          {t('manage.metadataProposals.acceptSelected')} ({chosen.length})
        </button>
      </div>

      {proposals.map(p => {
        const workFlags = p.rows.filter(r => isWorkFlag(r) && r.status === 'pending');
        return (
          <div key={p.proposal_id} className="space-y-2">
            <p className="text-xs text-gray-500">
              {new Date(p.created_at * 1000).toLocaleString()}
              <span className="ml-1 font-mono">{p.username}</span>
              {p.note && <> · <span className="text-gray-700">{p.note}</span></>}
            </p>
            {workFlags.length > 0 && (
              <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900" data-testid="work-flag">
                <p className="font-medium">{t('manage.metadataProposals.workFlag')}</p>
                {workFlags.map(r => <p key={r.index} className="mt-1 whitespace-pre-wrap">{r.note}</p>)}
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="text-left text-xs text-gray-500 border-b border-gray-200">
                    <th className="py-1 pr-2 w-6" />
                    <th className="py-1 pr-2">{t('manage.metadataProposals.colField')}</th>
                    <th className="py-1 pr-2">{t('manage.metadataProposals.colCurrent')}</th>
                    <th className="py-1 pr-2">{t('manage.metadataProposals.colProposed')}</th>
                    <th className="py-1 pr-2">{t('manage.metadataProposals.colSource')}</th>
                    <th className="py-1" />
                  </tr>
                </thead>
                <tbody>
                  {p.rows.map(row => {
                    const pick = { proposal_id: p.proposal_id, index: row.index };
                    const decidable = row.review_state === 'pending';
                    const flag = row.op === 'flag';
                    return (
                      <tr key={row.index} className={`border-b border-gray-100 align-top ${flag ? 'bg-amber-50/40' : ''}`}>
                        <td className="py-2 pr-2">
                          {decidable && (
                            <input type="checkbox" checked={selected.has(keyOf(pick))} disabled={busy}
                              onChange={() => toggle(pick)} aria-label={t('manage.metadataProposals.select')} />
                          )}
                        </td>
                        <td className="py-2 pr-2 whitespace-nowrap">
                          {fieldLabel[row.field] ?? row.field}
                          {flag && <><br /><span className="text-xs text-amber-800">{t('manage.metadataProposals.flag')}</span></>}
                        </td>
                        <td className="py-2 pr-2 text-gray-600">{!flag && renderValue(row.field, row.current)}</td>
                        <td className="py-2 pr-2">
                          {flag
                            ? <span className="whitespace-pre-wrap">{row.note}</span>
                            : <div className="font-semibold">{renderValue(row.field, row.proposed)}</div>}
                          {!flag && row.note && <p className="text-xs text-gray-600 whitespace-pre-wrap">{row.note}</p>}
                          {row.field === 'type' && !flag && (
                            <p className="text-xs text-amber-800">{t('manage.metadataProposals.typeWarning')}</p>
                          )}
                        </td>
                        <td className="py-2 pr-2 max-w-xs">{row.sources.map(renderSource)}</td>
                        <td className="py-2 whitespace-nowrap text-right">
                          {decidable ? (
                            <div className="flex gap-2 justify-end">
                              <button type="button" disabled={busy} onClick={() => void decide([pick], 'accept')}
                                className="text-xs font-medium text-green-700 hover:text-green-900 disabled:opacity-50">
                                {flag ? t('manage.metadataProposals.acknowledge') : t('manage.metadataProposals.accept')}
                              </button>
                              <button type="button" disabled={busy} onClick={() => void decide([pick], 'reject')}
                                className="text-xs font-medium text-red-700 hover:text-red-900 disabled:opacity-50">
                                {t('manage.metadataProposals.reject')}
                              </button>
                            </div>
                          ) : (
                            <div className="flex gap-2 justify-end items-baseline">
                              <span className={`text-xs ${row.review_state === 'accepted' ? 'text-green-700'
                                : row.review_state === 'rejected' ? 'text-gray-500' : 'text-amber-700'}`}>
                                {t(`manage.metadataProposals.state.${row.review_state}`)}
                              </span>
                              {row.status === 'pending' && (
                                <button type="button" disabled={busy} onClick={() => void decide([pick], 'reject')}
                                  className="text-xs font-medium text-red-700 hover:text-red-900 disabled:opacity-50">
                                  {t('manage.metadataProposals.reject')}
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </div>
  );
};

export default MetadataProposalsTab;
