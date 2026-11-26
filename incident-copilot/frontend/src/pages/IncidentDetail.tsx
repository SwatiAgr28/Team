import React, { useState, useEffect, useCallback } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Sparkles,
  CheckCircle2,
  AlertOctagon,
  Copy,
  Check,
  RotateCw,
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { api } from '../api/client';
import type {
  IncidentDetailResponse,
  IncidentStepItem,
  LogItem,
} from '../api/types';
import { SeverityBadge, RCABadge } from '../components/Badge';
import { ConfidenceRing } from '../components/ConfidenceRing';
import { Skeleton } from '../components/Skeleton';
import {
  formatDateTime,
  formatDuration,
  formatUsd,
  formatUtcIso,
} from '../lib/format';
import { useToast } from '../components/Toast';

export const IncidentDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const incidentId = Number(id);
  const { addToast } = useToast();

  const [incident, setIncident] = useState<IncidentDetailResponse | null>(null);
  const [steps, setSteps] = useState<IncidentStepItem[]>([]);
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isAnalyzing, setIsAnalyzing] = useState<boolean>(false);
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!incidentId) return;
    try {
      const [inc, stps, lgs] = await Promise.all([
        api.getIncident(incidentId),
        api.getIncidentSteps(incidentId).catch(() => []),
        api.getIncidentLogs(incidentId, { limit: 10 }).catch(() => ({ incident_id: incidentId, total: 0, logs: [] })),
      ]);

      setIncident(inc);
      setSteps(stps);
      setLogs(lgs.logs || []);
    } catch {
      // 404 or other error
    } finally {
      setIsLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleAnalyze = async () => {
    if (!incident) return;
    setIsAnalyzing(true);
    try {
      const res = await api.analyzeIncident(incident.id);
      addToast({
        type: 'success',
        title: 'Root Cause Analysis Completed',
        description: `Classified as ${res.rca?.category || 'analysis done'}`,
      });
      await loadData();
    } catch (err: any) {
      addToast({
        type: 'error',
        title: 'RCA Execution Failed',
        description: err.message || 'Failed to complete analysis.',
      });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleResolve = async () => {
    if (!incident) return;
    try {
      const res = await api.resolveIncident(incident.id);
      addToast({
        type: 'success',
        title: `Incident #${incident.id} Resolved`,
        description: 'Incident marked resolved successfully.',
      });
      setIncident((prev) => (prev ? { ...prev, status: res.incident.status, ended_at: res.incident.ended_at } : null));
    } catch (err: any) {
      addToast({
        type: 'error',
        title: 'Failed to Resolve Incident',
        description: err.message,
      });
    }
  };

  const copyCommand = (cmd: string) => {
    navigator.clipboard.writeText(cmd);
    setCopiedCmd(cmd);
    setTimeout(() => setCopiedCmd(null), 2000);
  };

  if (isLoading) {
    return (
      <div className="p-6 space-y-6 max-w-7xl mx-auto">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (!incident) {
    return (
      <div className="p-12 text-center max-w-lg mx-auto">
        <AlertOctagon className="w-12 h-12 text-crit mx-auto mb-3" />
        <h2 className="text-lg font-bold text-text mb-2">Incident #{incidentId} Not Found</h2>
        <p className="text-xs text-muted mb-4">The requested incident record does not exist in the database.</p>
        <Link to="/incidents" className="px-4 py-2 bg-primary text-bg font-semibold rounded-control text-xs">
          Back to Incidents List
        </Link>
      </div>
    );
  }

  const durationSec = incident.ended_at
    ? (new Date(incident.ended_at).getTime() - new Date(incident.started_at).getTime()) / 1000
    : (Date.now() - new Date(incident.started_at).getTime()) / 1000;

  // Window scores formatted for chart
  const windowScores = (incident.windows || []).map((w) => ({
    time: new Date(w.window_start).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    score: Number(w.score.toFixed(3)),
    threshold: Number(w.threshold.toFixed(3)),
    is_anomaly: w.is_anomaly,
  }));

  const summary = incident.summary || {};
  const rca = incident.rca;

  return (
    <div className="p-4 sm:p-6 space-y-6 max-w-7xl mx-auto">
      {/* Navigation Breadcrumb */}
      <div>
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-text mb-3"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Incidents</span>
        </Link>

        {/* Header Strip */}
        <div className="incident-card p-5">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="font-mono text-sm text-primary font-bold">#{incident.id}</span>
                <SeverityBadge severity={incident.severity} />
                <span
                  className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                    incident.status === 'open'
                      ? 'bg-crit/15 text-crit border border-crit/40 animate-pulse'
                      : 'bg-ok/15 text-ok border border-ok/40'
                  }`}
                >
                  {incident.status}
                </span>
                <RCABadge status={incident.rca_status} />
              </div>
              <h1 className="text-xl sm:text-2xl font-bold text-text">{incident.title}</h1>
              <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
                <span title={formatUtcIso(incident.started_at)}>
                  Started: <strong className="text-text">{formatDateTime(incident.started_at)}</strong>
                </span>
                {incident.ended_at && (
                  <span title={formatUtcIso(incident.ended_at)}>
                    Ended: <strong className="text-text">{formatDateTime(incident.ended_at)}</strong>
                  </span>
                )}
                <span>
                  Duration: <strong className="text-text font-mono">{formatDuration(durationSec)}</strong>
                </span>
                <span>
                  Peak Score: <strong className="text-crit font-mono">{incident.peak_score.toFixed(3)}</strong>
                </span>
              </div>
            </div>

            {/* Header Actions */}
            <div className="flex items-center gap-3">
              <button
                onClick={handleAnalyze}
                disabled={isAnalyzing}
                className="px-4 py-2 bg-ai text-bg font-bold rounded-control text-xs flex items-center gap-1.5 hover:bg-ai/90 disabled:opacity-50 transition-all shadow-glow"
              >
                <Sparkles className={`w-4 h-4 ${isAnalyzing ? 'animate-spin' : ''}`} />
                <span>{incident.rca_status === 'done' ? 'Re-run Analysis' : 'Analyze with AI'}</span>
              </button>

              {incident.status === 'open' && (
                <button
                  onClick={handleResolve}
                  className="px-4 py-2 bg-ok text-bg font-bold rounded-control text-xs flex items-center gap-1.5 hover:bg-ok/90 transition-all"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Mark Resolved</span>
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* AI Root Cause Analysis Card (Glow Border) */}
      <div className="ai-card p-6">
        <div className="flex items-center justify-between border-b border-ai/30 pb-4 mb-5">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-control bg-ai/20 text-ai border border-ai/40">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-text">AI Autonomous Root Cause Investigation</h2>
              <p className="text-xs text-muted">Multi-turn tool-augmented diagnostic agent</p>
            </div>
          </div>
          {rca?.confidence !== undefined && (
            <ConfidenceRing confidence={rca.confidence} size={64} strokeWidth={5} />
          )}
        </div>

        {/* State 1: Investigating in progress */}
        {isAnalyzing || incident.rca_status === 'running' ? (
          <div className="space-y-4 py-6">
            <div className="flex items-center gap-3 text-ai font-semibold text-sm">
              <RotateCw className="w-5 h-5 animate-spin" />
              <span>Investigation in progress... querying system metrics, logs, and telemetry</span>
            </div>
            {steps.length > 0 && (
              <div className="space-y-2 mt-4">
                {steps.map((st) => (
                  <div
                    key={st.idx}
                    className="flex items-start gap-2.5 p-2.5 rounded-control bg-surface-2/60 border border-border text-xs"
                  >
                    <CheckCircle2 className="w-4 h-4 text-ok flex-shrink-0 mt-0.5" />
                    <div>
                      <span className="font-mono text-ai font-semibold">{st.tool || st.kind}</span>
                      <p className="text-muted text-[11px] mt-0.5">{st.output_summary}</p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : incident.rca_status === 'done' && rca ? (
          /* State 2: Completed RCA */
          <div className="space-y-6">
            {/* Headline Root Cause */}
            <div className="p-4 rounded-control bg-surface-2/80 border border-ai/30 space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase bg-ai/20 text-ai border border-ai/40">
                  {rca.category}
                </span>
                <span className="text-xs text-muted">Confidence: {(rca.confidence * 100).toFixed(0)}%</span>
              </div>
              <h3 className="text-base font-bold text-text">{rca.root_cause}</h3>
              <p className="text-xs text-text/80 leading-relaxed">{rca.summary}</p>
            </div>

            {/* Diagnostic Evidence & Sources */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-muted mb-2.5">
                Diagnostic Evidence
              </h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(rca.evidence || []).map((ev, i) => (
                  <div key={i} className="p-3 rounded-control bg-surface-2/50 border border-border text-xs space-y-1">
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono uppercase bg-primary/15 text-primary border border-primary/30">
                      {ev.source}
                    </span>
                    <p className="text-text/90 leading-snug">{ev.observation}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Remediation Action Plan */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-muted mb-2.5">
                Recommended Remediation Plan
              </h4>
              <div className="space-y-2.5">
                {(rca.remediation || []).map((rem, i) => (
                  <div key={i} className="p-3 rounded-control bg-surface-2 border border-border space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-text">
                        {rem.priority}. {rem.action}
                      </span>
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-warn/15 text-warn">
                        Priority {rem.priority}
                      </span>
                    </div>
                    {rem.command && (
                      <div className="flex items-center justify-between p-2 rounded bg-bg border border-border font-mono text-[11px] text-accent-cyan">
                        <span className="truncate">{rem.command}</span>
                        <button
                          onClick={() => copyCommand(rem.command!)}
                          className="p-1 hover:text-text rounded text-muted"
                          title="Copy command to clipboard"
                        >
                          {copiedCmd === rem.command ? (
                            <Check className="w-3.5 h-3.5 text-ok" />
                          ) : (
                            <Copy className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Blast Radius & Ruled Out */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-3.5 rounded-control bg-surface-2 border border-border space-y-1">
                <span className="text-muted font-semibold uppercase text-[10px]">Blast Radius</span>
                <p className="text-text">{rca.blast_radius || 'Isolated to specific service.'}</p>
              </div>
              <div className="p-3.5 rounded-control bg-surface-2 border border-border space-y-1">
                <span className="text-muted font-semibold uppercase text-[10px]">Ruled Out Hypotheses</span>
                <ul className="list-disc list-inside text-muted space-y-0.5">
                  {(rca.ruled_out || []).map((r, i) => (
                    <li key={i} className="truncate">
                      {r}
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Token & Execution Metadata Footer */}
            <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between text-[11px] text-muted">
              <span>Model: {incident.rca_model || 'Claude 3.5 Sonnet'} ({incident.rca_mode || 'autonomous'})</span>
              <span>
                Tokens: {incident.tokens_in} in / {incident.tokens_out} out • Cost: {formatUsd(incident.est_cost_usd)}
              </span>
            </div>
          </div>
        ) : (
          /* State 3: Not Analyzed */
          <div className="py-8 text-center space-y-3">
            <p className="text-sm text-text font-medium">Root cause analysis has not been executed yet.</p>
            <p className="text-xs text-muted max-w-md mx-auto">
              Automated trigger requires severity ≥ medium and ≥ 3 anomalous windows. You can initiate investigation manually at any time.
            </p>
            <button
              onClick={handleAnalyze}
              className="px-4 py-2 bg-ai text-bg font-bold rounded-control text-xs inline-flex items-center gap-1.5 shadow-glow"
            >
              <Sparkles className="w-4 h-4" />
              <span>Trigger Manual Analysis Now</span>
            </button>
          </div>
        )}
      </div>

      {/* Anomaly Score Chart for Window */}
      <div className="incident-card p-5">
        <h3 className="text-base font-bold text-text mb-1">Incident Window Anomaly Scores</h3>
        <p className="text-xs text-muted mb-4">Anomaly scores captured across consecutive 10-second evaluation intervals</p>
        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={windowScores}>
              <CartesianGrid strokeDasharray="3 3" stroke="#26325A" opacity={0.5} />
              <XAxis dataKey="time" stroke="#8A94B8" fontSize={10} tickLine={false} />
              <YAxis domain={[0, 1]} stroke="#8A94B8" fontSize={10} tickLine={false} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#121A2F',
                  borderColor: '#26325A',
                  borderRadius: '8px',
                  fontSize: '11px',
                }}
              />
              <Line
                type="monotone"
                dataKey="score"
                stroke="#6C8CFF"
                strokeWidth={2}
                dot={{ r: 3, fill: '#F87171' }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Two Column Section: Top Templates & Error Samples */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Top Template Changes Table */}
        <div className="incident-card p-5">
          <h3 className="text-sm font-bold text-text mb-1">Top Template Divergence</h3>
          <p className="text-xs text-muted mb-4">Drain3 clusters with significant frequency changes</p>
          {summary.top_templates && summary.top_templates.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-[10px] text-muted uppercase">
                    <th className="pb-2">Template</th>
                    <th className="pb-2 text-right">Baseline</th>
                    <th className="pb-2 text-right">Now</th>
                    <th className="pb-2 text-right">Ratio</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40 font-mono">
                  {summary.top_templates.map((tpl: any, idx: number) => (
                    <tr key={idx} className="hover:bg-surface-2/50">
                      <td className="py-2 pr-2 text-text text-[11px] truncate max-w-xs">
                        {tpl.template}
                        {tpl.is_new && (
                          <span className="ml-1.5 px-1 py-0.5 rounded text-[9px] bg-primary/20 text-primary border border-primary/40 font-sans font-bold">
                            NEW
                          </span>
                        )}
                      </td>
                      <td className="py-2 text-right text-muted">{tpl.baseline_per_window?.toFixed(1) || '0.0'}</td>
                      <td className="py-2 text-right text-crit font-bold">{tpl.now_per_window || 0}</td>
                      <td className="py-2 text-right text-warn">{tpl.ratio?.toFixed(1) || '1.0'}x</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-muted">No template distribution divergence recorded.</p>
          )}
        </div>

        {/* Error Samples Panel */}
        <div className="incident-card p-5">
          <h3 className="text-sm font-bold text-text mb-1">Representative Error Logs</h3>
          <p className="text-xs text-muted mb-4">Sample stack traces and error messages</p>
          {summary.error_samples && summary.error_samples.length > 0 ? (
            <div className="space-y-2">
              {summary.error_samples.map((err: string, idx: number) => (
                <div
                  key={idx}
                  className="p-3 rounded-control bg-bg border border-crit/30 font-mono text-xs text-crit/90 whitespace-pre-wrap break-all"
                >
                  {err}
                </div>
              ))}
            </div>
          ) : logs.length > 0 ? (
            <div className="space-y-2">
              {logs.slice(0, 3).map((l: LogItem) => (
                <div
                  key={l.id}
                  className="p-3 rounded-control bg-bg border border-border font-mono text-xs text-text/90"
                >
                  <span className="text-primary mr-2">[{l.level}]</span>
                  {l.message}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-muted">No error logs captured during the incident window.</p>
          )}
        </div>
      </div>
    </div>
  );
};
