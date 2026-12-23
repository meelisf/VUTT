import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Map } from 'lucide-react';
import { EditIcon } from '../../components/icons';
import TasksButton from '../../components/tasks/TasksButton';

const LINK = 'flex items-center gap-1.5 text-xs px-2.5 py-1 rounded text-gray-500 hover:text-primary-700 '
  + 'hover:bg-primary-50 border border-gray-200 hover:border-primary-200 transition-colors';

/** Isikukaardi päise nupud: seoste kaart, ülesanded, muuda. */
const PersonCardActions: React.FC<{ personId: string; canEdit: boolean; backTo: string }> = ({ personId, canEdit, backTo }) => {
  const { t } = useTranslation('prosopography');
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      <Link to="#seosed-kaart" className={LINK}>
        <Map size={12} />
        {t('map.showRelations', 'Seoste kaart')}
      </Link>
      <TasksButton scope={{ person_id: personId }} />
      {canEdit && (
        <Link to={`/persons/${personId}/edit`} state={{ from: backTo }} className={LINK}>
          <EditIcon size={12} />
          {t('edit', 'Muuda')}
        </Link>
      )}
    </div>
  );
};

export default PersonCardActions;
