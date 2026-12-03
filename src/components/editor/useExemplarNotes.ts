/**
 * Teose paaris eksemplari piltide märkmed töölauale (#888): laetakse KORD teose kohta.
 * Moodulitasandi vahemälu EI ole — vastus sõltub kasutaja lugemisõigusest.
 * Tõrge = märkmeteta töölaud (lisainfo, mitte kriitiline).
 */
import { useEffect, useState } from 'react';
import { fetchExemplarNotes, type ExemplarImageNote } from '../../services/exemplarImagesService';

export function useExemplarNotes(workId: string | undefined, token: string | null): Record<string, ExemplarImageNote[]> {
  const [state, setState] = useState<{ workId?: string; notes: Record<string, ExemplarImageNote[]> }>({ notes: {} });
  useEffect(() => {
    if (!workId) return;
    let cancelled = false;
    fetchExemplarNotes(workId, token)
      .then(n => { if (!cancelled) setState({ workId, notes: n?.image_notes ?? {} }); })
      .catch(() => { if (!cancelled) setState({ workId, notes: {} }); });
    return () => { cancelled = true; };
  }, [workId, token]);
  // Teise teose vana vastus ei tohi vilksatada.
  return state.workId === workId ? state.notes : {};
}
