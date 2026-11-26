import React, { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { SettingsData } from '../api/types';
import { useToast } from '../components/Toast';
import { CardSkeleton } from '../components/Skeleton';
import {
  Sliders,
  Save,
  RotateCcw,
  Bot,
  Layers,
} from 'lucide-react';

export const SettingsPage: React.FC = () => {
  const { addToast } = useToast();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['settings'],
    queryFn: () => api.getSettings(),
  });

  const [form, setForm] = useState<SettingsData>({
    min_threshold: 0.65,
    rca_min_severity: 'medium',
    llm_mode: 'mock',
    open_min_anomalous: 2,
    quiet_windows: 6,
    window_seconds: 10,
    warmup_windows: 24,
    model: 'claude-sonnet-5-5',
    volume_cap: 200,
    merge_gap_seconds: 60,
  });

  useEffect(() => {
    if (data?.settings) {
      setForm(data.settings);
    }
  }, [data]);

  const updateMutation = useMutation({
    mutationFn: (updated: Partial<SettingsData>) => api.updateSettings(updated),
    onSuccess: (res) => {
      setForm(res.settings);
      queryClient.setQueryData(['settings'], res);
      addToast({
        type: 'success',
        title: 'Settings Saved',
        message: 'Pipeline and agent parameters have been updated.',
      });
    },
    onError: (err: any) => {
      addToast({
        type: 'error',
        title: 'Failed to Save Settings',
        message: err.message || 'Error updating settings.',
      });
    },
  });

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    updateMutation.mutate({
      min_threshold: Number(form.min_threshold),
      rca_min_severity: form.rca_min_severity,
      llm_mode: form.llm_mode,
      open_min_anomalous: Number(form.open_min_anomalous),
      quiet_windows: Number(form.quiet_windows),
    });
  };

  const handleReset = () => {
    if (data?.settings) {
      setForm(data.settings);
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardSkeleton />
        <CardSkeleton />
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-4xl">
      {/* Header */}
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight text-text">Pipeline & Agent Settings</h1>
          <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-primary/20 text-primary border border-primary/30">
            Runtime Config
          </span>
        </div>
        <p className="text-sm text-muted mt-1">
          Dynamically tune anomaly detection thresholds, incident grouping criteria, and LLM RCA agent behaviour.
        </p>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Detection & Thresholds Section */}
        <div className="bg-surface rounded-xl p-5 border border-border space-y-5">
          <div className="flex items-center gap-2 border-b border-border pb-3">
            <Sliders className="w-5 h-5 text-primary" />
            <h2 className="text-base font-semibold text-text">Anomaly Detector Parameters</h2>
          </div>

          {/* Adaptive Threshold Floor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <label className="text-sm font-medium text-text block">
                  Minimum Adaptive Threshold Floor (`MIN_THRESHOLD`)
                </label>
                <p className="text-xs text-muted">
                  The floor for adaptive thresholding: <code className="text-text font-mono">max(MIN_THRESHOLD, mean + 3·std)</code>.
                </p>
              </div>
              <span className="font-mono text-sm font-bold text-primary px-2.5 py-1 rounded bg-surface-2 border border-border">
                {Number(form.min_threshold).toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.40"
              max="0.95"
              step="0.01"
              value={form.min_threshold}
              onChange={(e) => setForm({ ...form, min_threshold: parseFloat(e.target.value) })}
              className="w-full accent-primary bg-surface-2 h-2 rounded-lg cursor-pointer"
            />
            <div className="flex justify-between text-[11px] text-muted font-mono">
              <span>0.40 (Sensitive)</span>
              <span>0.65 (Recommended Default)</span>
              <span>0.95 (Conservative)</span>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
            {/* Open Min Anomalous Windows */}
            <div>
              <label className="text-sm font-medium text-text block mb-1">
                Consecutive Anomalous Windows to Open Incident
              </label>
              <input
                type="number"
                min="1"
                max="10"
                value={form.open_min_anomalous}
                onChange={(e) =>
                  setForm({ ...form, open_min_anomalous: parseInt(e.target.value) || 1 })
                }
                className="w-full px-3 py-2 rounded-lg bg-surface-2 border border-border text-sm text-text font-mono focus:outline-none focus:border-primary"
              />
              <p className="text-[11px] text-muted mt-1">
                Default: 2 windows (20s) required to eliminate transient single-window noise.
              </p>
            </div>

            {/* Quiet Windows to Close */}
            <div>
              <label className="text-sm font-medium text-text block mb-1">
                Quiet Windows to Resolve Incident
              </label>
              <input
                type="number"
                min="1"
                max="30"
                value={form.quiet_windows}
                onChange={(e) => setForm({ ...form, quiet_windows: parseInt(e.target.value) || 1 })}
                className="w-full px-3 py-2 rounded-lg bg-surface-2 border border-border text-sm text-text font-mono focus:outline-none focus:border-primary"
              />
              <p className="text-[11px] text-muted mt-1">
                Default: 6 quiet windows (60s) before marking incident automatically resolved.
              </p>
            </div>
          </div>
        </div>

        {/* AI Agent Configuration */}
        <div className="bg-surface rounded-xl p-5 border border-border space-y-5">
          <div className="flex items-center gap-2 border-b border-border pb-3">
            <Bot className="w-5 h-5 text-ai" />
            <h2 className="text-base font-semibold text-text">AI RCA Agent Configuration</h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* LLM Mode */}
            <div>
              <label className="text-sm font-medium text-text block mb-1">LLM Execution Mode</label>
              <select
                value={form.llm_mode}
                onChange={(e) => setForm({ ...form, llm_mode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-surface-2 border border-border text-sm text-text font-medium focus:outline-none focus:border-primary"
              >
                <option value="mock">MOCK (Deterministic, Zero Latency & Cost)</option>
                <option value="cached">CACHED (Deterministic Golden Trace Fixtures)</option>
                <option value="live">LIVE (Anthropic Claude 3.5 Sonnet API)</option>
              </select>
              <p className="text-[11px] text-muted mt-1">
                MOCK and CACHED modes allow full interactive testing without an Anthropic API key.
              </p>
            </div>

            {/* Min Severity for RCA */}
            <div>
              <label className="text-sm font-medium text-text block mb-1">
                Minimum Severity for Auto-RCA
              </label>
              <select
                value={form.rca_min_severity}
                onChange={(e) => setForm({ ...form, rca_min_severity: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-surface-2 border border-border text-sm text-text font-medium focus:outline-none focus:border-primary"
              >
                <option value="low">Low (Analyze all incidents)</option>
                <option value="medium">Medium (Skip low-severity noise)</option>
                <option value="high">High (Only high & critical incidents)</option>
                <option value="critical">Critical (Emergency incidents only)</option>
              </select>
              <p className="text-[11px] text-muted mt-1">
                Preserves LLM quota by skipping auto-investigation for minor blips.
              </p>
            </div>
          </div>
        </div>

        {/* Read-Only Pipeline Architecture Values */}
        <div className="bg-surface rounded-xl p-5 border border-border space-y-4">
          <div className="flex items-center gap-2 border-b border-border pb-3">
            <Layers className="w-5 h-5 text-muted" />
            <h2 className="text-base font-semibold text-text">Pipeline Fixed Architecture Properties</h2>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
            <div className="p-3 rounded-lg bg-surface-2 border border-border">
              <span className="text-xs text-muted block mb-1">Window Size</span>
              <span className="font-mono font-bold text-text">{form.window_seconds}s</span>
              <span className="text-[11px] text-muted block mt-0.5">Fixed time bucket</span>
            </div>

            <div className="p-3 rounded-lg bg-surface-2 border border-border">
              <span className="text-xs text-muted block mb-1">Warmup Windows</span>
              <span className="font-mono font-bold text-text">{form.warmup_windows}</span>
              <span className="text-[11px] text-muted block mt-0.5">240s baseline fit</span>
            </div>

            <div className="p-3 rounded-lg bg-surface-2 border border-border">
              <span className="text-xs text-muted block mb-1">Model Version</span>
              <span className="font-mono font-bold text-text">{form.model || 'claude-sonnet-5-5'}</span>
              <span className="text-[11px] text-muted block mt-0.5">Target LLM</span>
            </div>

            <div className="p-3 rounded-lg bg-surface-2 border border-border">
              <span className="text-xs text-muted block mb-1">Merge Gap</span>
              <span className="font-mono font-bold text-text">{form.merge_gap_seconds || 60}s</span>
              <span className="text-[11px] text-muted block mt-0.5">Incident correlation</span>
            </div>
          </div>
        </div>

        {/* Save & Reset Buttons */}
        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-surface border border-border text-sm font-medium text-text hover:bg-surface-2 transition-colors"
          >
            <RotateCcw className="w-4 h-4 text-muted" />
            Reset to Stored
          </button>

          <button
            type="submit"
            disabled={updateMutation.isPending}
            className="inline-flex items-center gap-2 px-5 py-2 rounded-lg bg-primary hover:bg-primary/90 text-white text-sm font-semibold shadow-sm transition-all disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {updateMutation.isPending ? 'Saving...' : 'Save Changes'}
          </button>
        </div>
      </form>
    </div>
  );
};
