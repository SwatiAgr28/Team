import React from 'react';
import { Menu, Sun, Moon, Radio, Sparkles } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { useWebSocket } from '../hooks/useWebSocket';
import { useLiveStore } from '../hooks/useLiveStore';

interface TopBarProps {
  onToggleSidebar: () => void;
  isLight: boolean;
  onToggleTheme: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({ onToggleSidebar, isLight, onToggleTheme }) => {
  const { status } = useWebSocket();
  const { health, detectorState } = useLiveStore();
  const location = useLocation();

  const getPageTitle = (path: string): string => {
    if (path === '/') return 'Mission Control Overview';
    if (path.startsWith('/incidents/')) return 'Incident Investigation Detail';
    if (path.startsWith('/incidents')) return 'Detected Incidents';
    if (path.startsWith('/logs')) return 'Application Log Explorer';
    if (path.startsWith('/templates')) return 'Drain3 Template Clusters';
    if (path.startsWith('/demo')) return 'Fault Injection & Demo Control';
    if (path.startsWith('/evaluation')) return 'Autonomous Benchmark Evaluation';
    if (path.startsWith('/settings')) return 'Copilot Configuration & Settings';
    if (path.startsWith('/about')) return 'Project Architecture & Team';
    return 'Incident Copilot';
  };

  const isWarming = detectorState.state === 'warming_up';
  const progressPct = Math.round(detectorState.warmup_progress * 100);
  const llmMode = (health?.llm_mode || 'MOCK').toUpperCase();

  return (
    <header className="h-16 bg-surface/80 backdrop-blur-md border-b border-border px-4 flex items-center justify-between sticky top-0 z-20">
      <div className="flex items-center gap-3">
        <button
          onClick={onToggleSidebar}
          className="sm:hidden p-2 text-muted hover:text-text rounded-control hover:bg-surface-2"
          aria-label="Open sidebar menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <h1 className="text-base sm:text-lg font-bold text-text truncate">
          {getPageTitle(location.pathname)}
        </h1>
      </div>

      <div className="flex items-center gap-2 sm:gap-3">
        {/* Live WebSocket Connection Pill */}
        <div
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${
            status === 'live'
              ? 'bg-ok/15 text-ok border-ok/40'
              : status === 'reconnecting'
              ? 'bg-warn/15 text-warn border-warn/40 animate-pulse'
              : 'bg-crit/15 text-crit border-crit/40'
          }`}
          title={`WebSocket Status: ${status.toUpperCase()}`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              status === 'live'
                ? 'bg-ok animate-ping'
                : status === 'reconnecting'
                ? 'bg-warn'
                : 'bg-crit'
            }`}
          />
          <span className="capitalize hidden md:inline">{status}</span>
        </div>

        {/* Detector State Chip */}
        <div
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
            isWarming
              ? 'bg-warn/15 text-warn border-warn/30'
              : 'bg-primary/15 text-primary border-primary/30'
          }`}
          title={
            isWarming
              ? `Detector is warming up (${detectorState.windows_scored}/24 windows)`
              : 'Detector ready: Half-Space Trees & Welford baselines active'
          }
        >
          <Radio className="w-3.5 h-3.5 flex-shrink-0" />
          <span className="hidden sm:inline">
            {isWarming ? `Warming up (${progressPct}%)` : 'Monitoring'}
          </span>
        </div>

        {/* LLM Mode Chip */}
        <div
          className="flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-ai/15 text-ai border border-ai/30"
          title={`RCA Intelligence Mode: ${llmMode}`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span className="text-[11px] font-bold">{llmMode}</span>
        </div>

        {/* Theme Toggle */}
        <button
          onClick={onToggleTheme}
          className="p-2 text-muted hover:text-text rounded-control hover:bg-surface-2 transition-colors border border-border"
          aria-label="Toggle dark/light theme"
          title={`Switch to ${isLight ? 'Dark' : 'Light'} theme`}
        >
          {isLight ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
        </button>
      </div>
    </header>
  );
};
