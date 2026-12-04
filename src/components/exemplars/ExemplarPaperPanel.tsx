/**
 * Eksemplari „Paber" vahekaardi sisu (#696): vaatlused kaartidena. Laeb vaatlused esimesel
 * avamisel (vahekaart renderdub ainult aktiivsena).
 */
import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { fetchObservations, type Observation } from '../../services/exemplarObservationsService';
import ObservationCard from './ObservationCard';

const ExemplarPaperPanel: React.FC<{ workId: string; exemplarId: string; authToken: string | null }> = ({
  workId, exemplarId, authToken,
}) => {
  const { t } = useTranslation(['workspace', 'common']);
  const [obs, setObs] = useState<Observation[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setObs(null);
    setError(false);
    fetchObservations(workId, exemplarId, authToken)
      .then(f => { if (!cancelled) setObs(f.observations); })
      .catch(() => { if (!cancelled) setError(true); });
    return () => { cancelled = true; };
  }, [workId, exemplarId, authToken]);

  if (error) return <p className="px-4 sm:px-5 py-3 text-sm text-red-700">{t('exemplarPaper.loadError')}</p>;
  if (!obs) return <div className="px-4 sm:px-5 py-3"><Loader2 className="w-5 h-5 animate-spin text-primary-600" /></div>;
  if (obs.length === 0) return <p className="px-4 sm:px-5 py-3 text-sm text-gray-500">{t('exemplarPaper.empty')}</p>;
  return (
    <div data-testid="exemplar-paper" className="px-4 sm:px-5 py-3 space-y-3">
      {obs.map((o, i) => <ObservationCard key={o.id} observation={o} index={i} />)}
    </div>
  );
};

export default ExemplarPaperPanel;
