import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Database,
  Cpu,
  Layers,
  Sparkles,
  ArrowRight,
  TrendingDown,
  Server,
  Network,
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  AreaChart,
  Area,
  ReferenceLine,
  CartesianGrid,
} from 'recharts';
import { useLiveStore } from '../hooks/useLiveStore';
import { formatNumber, formatUsd, formatRelativeTime } from '../lib/format';
import { SeverityBadge, RCABadge } from '../components/Badge';
import { CardSkeleton } from '../components/Skeleton';
import { EmptyState } from '../components/EmptyState';

export const OverviewPage: React.FC = () => {
  const {
    openIncidents,
    scores,
    volume,
    metrics,
    savings,
    recentIncidents,
    detectorState,
    currentScore,
    currentThreshold,
    health,
    isLoading,
  } = useLiveStore();

  const [scoreTimeRange, setScoreTimeRange] = useState<number>(30); // 5, 15, 30 minutes

  if (isLoading && scores.length === 0) {
    return (
      <div className="p-6 space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <CardSkeleton key={i} />
          ))}
        </div>
      </div>
    );
  }

  // Filter scores for selected time range
  const now = Date.now();
  const rangeCutoff = now - scoreTimeRange * 60 * 1000;
  const filteredScores = scores
    .filter((s) => new Date(s.ts).getTime() >= rangeCutoff)
    .map((s) => ({
      time: new Date(s.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      score: Number(s.score.toFixed(4)),
      threshold: Number(s.threshold.toFixed(4)),
      is_anomaly: s.is_anomaly,
      logs_count: s.logs_count,
    }));

  // Sparkline data for logs/min
  const sparklineData = volume.slice(-12).map((v) => ({ val: v.total }));
  const latestLogsPerMin = volume.length > 0 ? volume[volume.length - 1].total : 0;

  // Latest telemetry
  const latestMetric = metrics.length > 0 ? metrics[metrics.length - 1] : null;

  return (
    <div className="p-4 sm:p-6 space-y-6 max-w-7xl mx-auto">
      {/* Warm-Up Warning Panel */}
      {detectorState.state === 'warming_up' && (
        <div className="incident-card p-4 border-warn/40 bg-warn/10 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-warn font-semibold text-sm">
              <Activity className="w-4 h-4 animate-spin" />
              <span>Anomaly Detector Warm-Up in Progress</span>
            </div>
            <p className="text-xs text-text/80 max-w-2xl">
              Learning baseline statistics via Half-Space Trees and Welford algorithm. Scored{' '}
              <strong className="text-warn">{detectorState.windows_scored}</strong> / 24 windows (
              {Math.round(detectorState.warmup_progress * 100)}%). Anomalies and alerts are suppressed until warm-up completes.
            </p>
          </div>
          <div className="w-full sm:w-48 bg-surface-2 rounded-full h-2.5 overflow-hidden border border-border">
            <div
              className="bg-warn h-2.5 rounded-full transition-all duration-300"
              style={{ width: `${Math.round(detectorState.warmup_progress * 100)}%` }}
            />
          </div>
        </div>
      )}

      {/* KPI Row (5 Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {/* 1. Logs/Min */}
        <div className="incident-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-muted text-xs font-medium">
            <span>Logs / Min</span>
            <Layers className="w-4 h-4 text-accent-cyan" />
          </div>
          <div className="mt-2 flex items-baseline justify-between">
            <span className="text-2xl font-bold text-text font-mono">
              {formatNumber(latestLogsPerMin)}
            </span>
            <div className="w-16 h-7">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={sparklineData}>
                  <Area
                    type="monotone"
                    dataKey="val"
                    stroke="#22D3EE"
                    fill="#22D3EE"
                    fillOpacity={0.2}
                    strokeWidth={1.5}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
          <span className="text-[11px] text-muted mt-1">Live ingest rate</span>
        </div>

        {/* 2. Anomaly Score Now */}
        <div className="incident-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-muted text-xs font-medium">
            <span>Anomaly Score</span>
            <Activity
              className={`w-4 h-4 ${
                currentScore >= currentThreshold ? 'text-crit animate-pulse' : 'text-ok'
              }`}
            />
          </div>
          <div className="mt-2">
            <span
              className={`text-2xl font-bold font-mono ${
                currentScore >= currentThreshold ? 'text-crit' : 'text-ok'
              }`}
            >
              {currentScore.toFixed(3)}
            </span>
            <span className="text-xs text-muted ml-2">/ th {currentThreshold.toFixed(2)}</span>
          </div>
          <span className="text-[11px] text-muted mt-1">
            {currentScore >= currentThreshold ? 'Threshold exceeded!' : 'Normal bounds'}
          </span>
        </div>

        {/* 3. Open Incidents */}
        <div className="incident-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-muted text-xs font-medium">
            <span>Open Incidents</span>
            <AlertTriangle
              className={`w-4 h-4 ${
                openIncidents.length > 0 ? 'text-crit' : 'text-muted'
              }`}
            />
          </div>
          <div className="mt-2">
            <span
              className={`text-2xl font-bold font-mono ${
                openIncidents.length > 0 ? 'text-crit' : 'text-text'
              }`}
            >
              {openIncidents.length}
            </span>
          </div>
          <span className="text-[11px] text-muted mt-1">
            {openIncidents.length > 0
              ? `${openIncidents.length} active investigation`
              : 'All systems normal'}
          </span>
        </div>

        {/* 4. Total Logs Processed */}
        <div className="incident-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-muted text-xs font-medium">
            <span>Total Logs Ingested</span>
            <Database className="w-4 h-4 text-primary" />
          </div>
          <div className="mt-2">
            <span className="text-2xl font-bold text-text font-mono">
              {formatNumber(savings?.logs_processed || health?.collector.lines_seen || 0)}
            </span>
          </div>
          <span className="text-[11px] text-muted mt-1">
            {formatNumber(savings?.windows_scored || 0)} windows scored
          </span>
        </div>

        {/* 5. LLM Calls & Efficiency */}
        <div className="incident-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-muted text-xs font-medium">
            <span>AI Root Cause Calls</span>
            <Sparkles className="w-4 h-4 text-ai" />
          </div>
          <div className="mt-2">
            <span className="text-2xl font-bold text-ai font-mono">
              {savings?.llm_calls || 0}
            </span>
          </div>
          <span className="text-[11px] text-ok flex items-center gap-1 mt-1 truncate">
            <TrendingDown className="w-3.5 h-3.5 flex-shrink-0" />
            <span>Saved {savings?.reduction_vs_per_log_pct || 100}% vs per-log</span>
          </span>
        </div>
      </div>

      {/* Big Chart: Anomaly Score */}
      <div className="incident-card p-5">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-base font-bold text-text">Live Anomaly Detection Score</h2>
            <p className="text-xs text-muted">
              Half-Space Trees mass distribution + deterministic rule score vs adaptive threshold
            </p>
          </div>
          {/* Time range buttons */}
          <div className="flex items-center bg-surface-2 p-1 rounded-control border border-border text-xs">
            {[5, 15, 30].map((mins) => (
              <button
                key={mins}
                onClick={() => setScoreTimeRange(mins)}
                className={`px-3 py-1 rounded font-medium transition-colors ${
                  scoreTimeRange === mins
                    ? 'bg-primary text-bg font-bold shadow-sm'
                    : 'text-muted hover:text-text'
                }`}
              >
                {mins}m
              </button>
            ))}
          </div>
        </div>

        <div className="h-64 w-full">
          {filteredScores.length === 0 ? (
            <div className="h-full flex items-center justify-center text-xs text-muted">
              Waiting for initial window scores...
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={filteredScores}>
                <CartesianGrid strokeDasharray="3 3" stroke="#26325A" opacity={0.6} />
                <XAxis dataKey="time" stroke="#8A94B8" fontSize={11} tickLine={false} />
                <YAxis domain={[0, 1]} stroke="#8A94B8" fontSize={11} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#121A2F',
                    borderColor: '#26325A',
                    borderRadius: '8px',
                    color: '#E6EAF5',
                    fontSize: '12px',
                  }}
                />
                <ReferenceLine
                  y={currentThreshold}
                  stroke="#FBBF24"
                  strokeDasharray="4 4"
                  label={{ value: 'Threshold', fill: '#FBBF24', fontSize: 10, position: 'right' }}
                />
                <Line
                  type="monotone"
                  dataKey="score"
                  stroke="#6C8CFF"
                  strokeWidth={2}
                  dot={{ r: 2, fill: '#6C8CFF' }}
                  activeDot={{ r: 5, fill: '#F87171' }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      {/* Grid of Two Supporting Charts: Log Volume & Latency/Error Rate */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Log Volume Stacked Area */}
        <div className="incident-card p-5">
          <h3 className="text-sm font-bold text-text mb-1">Log Volume by Level</h3>
          <p className="text-xs text-muted mb-4">Per-minute breakdown across INFO, WARN, ERROR</p>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={volume}>
                <CartesianGrid strokeDasharray="3 3" stroke="#26325A" opacity={0.5} />
                <XAxis dataKey="time" stroke="#8A94B8" fontSize={10} tickLine={false} />
                <YAxis stroke="#8A94B8" fontSize={10} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#121A2F',
                    borderColor: '#26325A',
                    borderRadius: '8px',
                    fontSize: '11px',
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="INFO"
                  stackId="1"
                  stroke="#22D3EE"
                  fill="#22D3EE"
                  fillOpacity={0.3}
                />
                <Area
                  type="monotone"
                  dataKey="WARNING"
                  stackId="1"
                  stroke="#FBBF24"
                  fill="#FBBF24"
                  fillOpacity={0.6}
                />
                <Area
                  type="monotone"
                  dataKey="ERROR"
                  stackId="1"
                  stroke="#F87171"
                  fill="#F87171"
                  fillOpacity={0.8}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Latency p95 & 5xx Rate */}
        <div className="incident-card p-5">
          <h3 className="text-sm font-bold text-text mb-1">Latency p95 & 5xx Error Rate</h3>
          <p className="text-xs text-muted mb-4">Application response time and failure ratio</p>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={metrics}>
                <CartesianGrid strokeDasharray="3 3" stroke="#26325A" opacity={0.5} />
                <XAxis dataKey="time" stroke="#8A94B8" fontSize={10} tickLine={false} />
                <YAxis
                  yAxisId="left"
                  stroke="#8A94B8"
                  fontSize={10}
                  tickLine={false}
                  unit="ms"
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  domain={[0, 1]}
                  stroke="#F87171"
                  fontSize={10}
                  tickLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#121A2F',
                    borderColor: '#26325A',
                    borderRadius: '8px',
                    fontSize: '11px',
                  }}
                />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="p95_latency"
                  name="p95 Latency"
                  stroke="#22D3EE"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="error_rate_5xx"
                  name="5xx Rate"
                  stroke="#F87171"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Bottom Section: Live Incidents Feed & Cost Savings Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Live Incident Feed (Latest 5) */}
        <div className="incident-card p-5 lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-bold text-text">Recent Incident Feed</h3>
              <p className="text-xs text-muted">Latest detected incidents with RCA status</p>
            </div>
            <Link
              to="/incidents"
              className="text-xs text-primary hover:underline flex items-center gap-1 font-semibold"
            >
              <span>View All</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {recentIncidents.length === 0 ? (
            <EmptyState
              title="No Incidents Detected"
              description="Your applications and databases are healthy. Test detection by injecting a fault in Demo Control."
            />
          ) : (
            <div className="space-y-2.5">
              {recentIncidents.map((inc) => (
                <Link
                  key={inc.id}
                  to={`/incidents/${inc.id}`}
                  className="block p-3.5 rounded-control bg-surface-2/60 border border-border/80 hover:border-primary/50 hover:bg-surface-2 transition-all"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span className="font-mono text-xs text-muted">#{inc.id}</span>
                      <SeverityBadge severity={inc.severity} />
                      <span className="font-semibold text-sm text-text truncate">{inc.title}</span>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      <RCABadge status={inc.rca_status} />
                      <span className="text-xs text-muted">
                        {formatRelativeTime(inc.started_at)}
                      </span>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Cost Savings Comparison Card */}
        <div className="incident-card p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 text-ai font-bold text-base mb-1">
              <Sparkles className="w-4 h-4" />
              <span>Cost Savings vs Naive LLM</span>
            </div>
            <p className="text-xs text-muted mb-4">
              Two-stage architecture triggers AI reasoning only on anomaly confirmation.
            </p>

            <div className="space-y-4">
              {/* Naive Per-Log LLM */}
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-muted">Naive Per-Log LLM</span>
                  <span className="font-mono text-crit font-bold">
                    {formatUsd(savings?.est_naive_cost_usd || 0)}
                  </span>
                </div>
                <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden border border-border">
                  <div className="bg-crit h-2 rounded-full w-full" />
                </div>
                <span className="text-[10px] text-muted">
                  {formatNumber(savings?.naive_llm_calls || 0)} calls
                </span>
              </div>

              {/* Naive Batched LLM */}
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-muted">Naive 20-Log Batching</span>
                  <span className="font-mono text-warn font-semibold">
                    {formatUsd((savings?.est_naive_cost_usd || 0) / 20)}
                  </span>
                </div>
                <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden border border-border">
                  <div className="bg-warn h-2 rounded-full w-[25%]" />
                </div>
                <span className="text-[10px] text-muted">
                  {formatNumber(savings?.naive_batched_calls || 0)} calls
                </span>
              </div>

              {/* Incident Copilot */}
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-ok font-semibold">Incident Copilot</span>
                  <span className="font-mono text-ok font-bold">
                    {formatUsd(savings?.est_cost_usd || 0)}
                  </span>
                </div>
                <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden border border-border">
                  <div className="bg-ok h-2 rounded-full w-[2%]" />
                </div>
                <span className="text-[10px] text-ok font-semibold">
                  {savings?.llm_calls || 0} calls ({savings?.reduction_vs_per_log_pct || 100}% reduction)
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-border/60 text-[11px] text-muted">
            Pricing: Claude 3.5 Sonnet ($3/M in, $15/M out)
          </div>
        </div>
      </div>

      {/* System Health Telemetry Mini-Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <div className="incident-card p-3.5 flex items-center gap-3">
          <div className="p-2 rounded-control bg-primary/15 text-primary border border-primary/30">
            <Cpu className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] text-muted uppercase tracking-wider">Demo App CPU</div>
            <div className="text-base font-bold font-mono text-text">
              {latestMetric?.cpu_demo.toFixed(1) || '0.0'}%
            </div>
          </div>
        </div>

        <div className="incident-card p-3.5 flex items-center gap-3">
          <div className="p-2 rounded-control bg-accent-cyan/15 text-accent-cyan border border-accent-cyan/30">
            <Server className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] text-muted uppercase tracking-wider">Memory RSS</div>
            <div className="text-base font-bold font-mono text-text">
              {Math.round(latestMetric?.mem_demo || 0)} MB
            </div>
          </div>
        </div>

        <div className="incident-card p-3.5 flex items-center gap-3">
          <div className="p-2 rounded-control bg-ai/15 text-ai border border-ai/30">
            <Network className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] text-muted uppercase tracking-wider">TCP Established</div>
            <div className="text-base font-bold font-mono text-text">
              {health?.sampler.running ? 'Normal' : '—'}
            </div>
          </div>
        </div>

        <div className="incident-card p-3.5 flex items-center gap-3">
          <div className="p-2 rounded-control bg-ok/15 text-ok border border-ok/30">
            <Database className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] text-muted uppercase tracking-wider">DB Active Conns</div>
            <div className="text-base font-bold font-mono text-text">
              {latestMetric?.db_connections || 0}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
