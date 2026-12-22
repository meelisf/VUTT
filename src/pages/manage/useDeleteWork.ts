/** Terve teose kustutamine: kinnitussõna, päring ja suunamine töölauale. */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { deleteWork } from '../../services/workApi';

export function useDeleteWork(workId: string | undefined, authToken: string | null) {
  const { t } = useTranslation(['workspace', 'common']);
  const navigate = useNavigate();
  const [deleteWorkConfirm, setDeleteWorkConfirm] = useState(false);
  const [deleteWorkInput, setDeleteWorkInput] = useState('');
  const [deletingWork, setDeletingWork] = useState(false);
  const [deleteWorkError, setDeleteWorkError] = useState<string | null>(null);

  const handleDeleteWork = async () => {
    if (!workId || !authToken) return;
    setDeletingWork(true);
    setDeleteWorkError(null);
    try {
      await deleteWork(workId, authToken);
      navigate('/');
    } catch {
      setDeleteWorkError(t('management.deleteWorkError'));
    } finally {
      setDeletingWork(false);
    }
  };

  return {
    deleteWorkConfirm, setDeleteWorkConfirm, deleteWorkInput, setDeleteWorkInput,
    deletingWork, deleteWorkError, setDeleteWorkError, handleDeleteWork,
  };
}

export type DeleteWorkState = ReturnType<typeof useDeleteWork>;
