/**
 * „Kopeeri link" eksemplari vaate modaalide päisesse: püsiv link avatud pildile või
 * kõrvutusele (nt lehe kommentaari panemiseks). Link koostab kutsuja — siin ainult
 * lõikelauale kirjutus ja tagasiside.
 */
import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Check, Link2 } from 'lucide-react';
import { useNotify } from '../../contexts/FeedbackContext';

const CopyLinkButton: React.FC<{ url: string }> = ({ url }) => {
  const { t } = useTranslation('workspace');
  const notify = useNotify();
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const id = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(id);
  }, [copied]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      // Lõikelaud keelatud (nt http, õigus puudub) — näita linki, et saaks käsitsi võtta.
      notify(`${t('exemplarPage.copyLinkFailed')}: ${url}`, 'warning');
    }
  };

  return (
    // Väike ikoonnupp (#888): päises on esmane „Kõrvuta", link on kõrvaltegevus.
    <button type="button" onClick={() => void copy()} data-testid="copy-link"
      title={copied ? t('exemplarPage.linkCopied') : t('exemplarPage.copyLinkHint')}
      aria-label={t('exemplarPage.copyLink')}
      className="p-1.5 rounded text-gray-500 hover:text-gray-900 hover:bg-gray-100">
      {copied ? <Check size={16} className="text-green-700" /> : <Link2 size={16} />}
    </button>
  );
};

export default CopyLinkButton;
