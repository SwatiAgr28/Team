import React from 'react';
import { AlertOctagon, ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useLiveStore } from '../hooks/useLiveStore';
import { getSeverityBadge } from '../lib/format';

export const OpenIncidentBanner: React.FC = () => {
  const { openIncidents } = useLiveStore();

  if (openIncidents.length === 0) return null;

  const topIncident = openIncidents[0];
  const sevConfig = getSeverityBadge(topIncident.severity);

  return (
    <div className="bg-crit/15 border-b border-crit/40 px-4 py-2.5 flex items-center justify-between text-sm animate-fadeIn">
      <div className="flex items-center gap-2.5 overflow-hidden">
        <AlertOctagon className="w-5 h-5 text-crit flex-shrink-0 animate-bounce" />
        <span className="font-semibold text-crit">
          {openIncidents.length === 1
            ? '1 Active Incident Detected:'
            : `${openIncidents.length} Active Incidents Detected:`}
        </span>
        <span
          className={`px-2 py-0.5 text-xs font-bold rounded ${sevConfig.className}`}
        >
          {sevConfig.label}
        </span>
        <span className="font-medium text-text truncate">{topIncident.title}</span>
      </div>

      <Link
        to={`/incidents/${topIncident.id}`}
        className="flex items-center gap-1.5 text-xs font-semibold text-crit hover:text-text hover:underline ml-3 flex-shrink-0"
      >
        <span>View Incident #{topIncident.id}</span>
        <ArrowRight className="w-3.5 h-3.5" />
      </Link>
    </div>
  );
};
