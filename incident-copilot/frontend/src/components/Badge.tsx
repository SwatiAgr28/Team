import React from 'react';
import { getSeverityBadge, getLevelBadge } from '../lib/format';

export interface SeverityBadgeProps {
  severity: string | null | undefined;
  className?: string;
}

export const SeverityBadge: React.FC<SeverityBadgeProps> = ({ severity, className = '' }) => {
  const config = getSeverityBadge(severity);
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold tracking-wider uppercase ${config.className} ${className}`}
    >
      {config.label}
    </span>
  );
};

export interface LevelBadgeProps {
  level: string;
  className?: string;
}

export const LevelBadge: React.FC<LevelBadgeProps> = ({ level, className = '' }) => {
  const config = getLevelBadge(level);
  return (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-mono font-bold tracking-wider uppercase ${config.className} ${className}`}
    >
      {config.label}
    </span>
  );
};

export interface RCABadgeProps {
  status: string;
  className?: string;
}

export const RCABadge: React.FC<RCABadgeProps> = ({ status, className = '' }) => {
  const s = (status || 'none').toLowerCase();
  let colorCls = 'bg-muted/15 text-muted border-muted/30';

  if (s === 'done') colorCls = 'bg-ok/15 text-ok border-ok/40';
  else if (s === 'running' || s === 'queued') colorCls = 'bg-ai/15 text-ai border-ai/40 animate-pulse';
  else if (s === 'failed') colorCls = 'bg-crit/15 text-crit border-crit/40';
  else if (s === 'skipped') colorCls = 'bg-surface-2 text-muted border-border';

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${colorCls} ${className}`}
    >
      {s === 'done' ? 'RCA Complete' : s === 'running' ? 'Investigating...' : s.toUpperCase()}
    </span>
  );
};
