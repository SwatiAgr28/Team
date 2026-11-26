import React, { useState, useEffect } from 'react';
import {
  PlaySquare,
  AlertOctagon,
  RefreshCw,
  PowerOff,
  Flame,
  Clock,
  CheckCircle2,
  Cpu,
  Database,
  Network,
  Radio,
  Sparkles,
} from 'lucide-react';
import { api } from '../api/client';
import type { FaultItem } from '../api/types';
import { useLiveStore } from '../hooks/useLiveStore';
import { useWebSocket } from '../hooks/useWebSocket';
import { useToast } from '../components/Toast';

export const DemoControlPage: React.FC = () => {
  const { detectorState } = useLiveStore();
  const { addToast } = useToast();

  const [faults, setFaults] = useState<FaultItem[]>([]);
  const [autoRevertSec, setAutoRevertSec] = useState<Record<string, number>>({
    cpu: 120,
    memleak: 120,
    pool_exhaust: 120,
    bad_deploy: 120,
    slow_db: 120,
    tcp_leak: 120,
  });

  // Guided scenario state
  const [scenarioStep, setScenarioStep] = useState<number>(0); // 0 = not running, 1..6
  const [scenarioStartTs, setScenarioStartTs] = useState<number>(0);
  const [stepTimestamps, setStepTimestamps] = useState<Record<number, number>>({});

  const loadFaults = async () => {
    try {
      const res = await api.getFaults();
      setFaults(res.faults);
    } catch {
      //
    }
  };

  useEffect(() => {
    loadFaults();
  }, []);

  // Listen to WebSocket events to update fault toggle states and advance guided scenario
  useWebSocket('*', (event) => {
    if (event.type === 'fault_changed') {
      const { fault, active } = event.data;
      setFaults((prev) =>
        prev.map((f) => (f.name === fault ? { ...f, active } : f))
      );
    }

    // Guided scenario automated advancement based on actual backend WebSocket events
    if (scenarioStep > 0) {
      if (scenarioStep === 1 && event.type === 'window_score' && event.data.is_anomaly) {
        // Step 2: Detected anomaly
        setScenarioStep(2);
        setStepTimestamps((prev) => ({ ...prev, 2: Date.now() }));
      } else if (scenarioStep <= 2 && event.type === 'incident_opened') {
        // Step 3: Incident opened
        setScenarioStep(3);
        setStepTimestamps((prev) => ({ ...prev, 3: Date.now() }));
      } else if (scenarioStep === 3 && event.type === 'rca_started') {
        // Step 4: AI investigates
        setScenarioStep(4);
        setStepTimestamps((prev) => ({ ...prev, 4: Date.now() }));
      } else if (scenarioStep <= 4 && event.type === 'rca_completed') {
        // Step 5: Root cause diagnosed
        setScenarioStep(5);
        setStepTimestamps((prev) => ({ ...prev, 5: Date.now() }));
      } else if (scenarioStep === 5 && event.type === 'incident_closed') {
        // Step 6: Recovered
        setScenarioStep(6);
        setStepTimestamps((prev) => ({ ...prev, 6: Date.now() }));
      }
    }
  });

  const toggleFault = async (name: string, currentState: boolean) => {
    const nextState = currentState ? 'off' : 'on';
    const dur = nextState === 'on' ? autoRevertSec[name] || 120 : undefined;

    try {
      await api.toggleFault(name, nextState, dur);
      addToast({
        type: nextState === 'on' ? 'warn' : 'info',
        title: `Fault '${name}' set to ${nextState.toUpperCase()}`,
        description: nextState === 'on' ? `Auto-reverting in ${dur}s` : 'Fault disabled.',
      });
      await loadFaults();
    } catch (err: any) {
      addToast({
        type: 'error',
        title: `Failed to toggle fault '${name}'`,
        description: err.message,
      });
    }
  };

  const stopAllFaults = async () => {
    try {
      for (const f of faults) {
        if (f.active) {
          await api.toggleFault(f.name, 'off');
        }
      }
      addToast({
        type: 'success',
        title: 'All Faults Stopped',
        description: 'Demo application returned to healthy state.',
      });
      await loadFaults();
    } catch (err: any) {
      addToast({ type: 'error', title: 'Error stopping faults', description: err.message });
    }
  };

  const handleResetDetector = async () => {
    try {
      await api.resetDetector();
      addToast({
        type: 'info',
        title: 'Detector Reset',
        description: 'Half-Space Trees model and baseline histories reset.',
      });
    } catch (err: any) {
      addToast({ type: 'error', title: 'Reset failed', description: err.message });
    }
  };

  const startGuidedScenario = async () => {
    setScenarioStep(1);
    const start = Date.now();
    setScenarioStartTs(start);
    setStepTimestamps({ 1: start });

    // Step 1: Inject bad_deploy fault
    try {
      await api.toggleFault('bad_deploy', 'on', 180);
      addToast({
        type: 'warn',
        title: 'Scenario Started: Bad Deployment Injected',
        description: 'Monitoring live pipeline for anomaly detection and autonomous RCA.',
      });
    } catch (err: any) {
      addToast({ type: 'error', title: 'Scenario failed to start', description: err.message });
      setScenarioStep(0);
    }
  };

  const endGuidedScenario = async () => {
    try {
      await api.toggleFault('bad_deploy', 'off');
      setScenarioStep(0);
      addToast({
        type: 'info',
        title: 'Scenario Concluded',
        description: 'Deployment rolled back to healthy release.',
      });
    } catch {
      setScenarioStep(0);
    }
  };

  const getFaultIcon = (name: string) => {
    switch (name) {
      case 'cpu':
        return Cpu;
      case 'memleak':
        return Flame;
      case 'pool_exhaust':
      case 'slow_db':
        return Database;
      case 'bad_deploy':
        return AlertOctagon;
      case 'tcp_leak':
      default:
        return Network;
    }
  };

  const getExpectedSymptoms = (name: string) => {
    switch (name) {
      case 'cpu':
        return 'CPU utilization spikes to 100%; latency increases slightly.';
      case 'memleak':
        return 'Allocates 5 MB/sec up to 500 MB; memory RSS grows monotonically.';
      case 'pool_exhaust':
        return 'Active DB connections reach 5/5 max limit; checkout queries stall.';
      case 'bad_deploy':
        return '60% HTTP 500 errors on POST /checkout due to NullPointerException.';
      case 'slow_db':
        return '1.5s injected sleep on GET /products; p95 latency jumps to >2500 ms.';
      case 'tcp_leak':
        return '300 sockets opened to sink server; ESTABLISHED socket count reaches ~600.';
      default:
        return 'Metric anomaly.';
    }
  };

  return (
    <div className="p-4 sm:p-6 space-y-6 max-w-7xl mx-auto">
      {/* Warm-Up Warning Banner */}
      {detectorState.state === 'warming_up' && (
        <div className="incident-card p-4 border-warn/40 bg-warn/10 flex items-center gap-3 text-warn text-xs">
          <Radio className="w-5 h-5 flex-shrink-0 animate-pulse" />
          <div>
            <strong className="font-bold">Detector is currently warming up: </strong>
            Fault injection is permitted, but alert thresholds and baseline models are still calibrating.
          </div>
        </div>
      )}

      {/* Header & Global Action Bar */}
      <div className="incident-card p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-text">Fault Injection & Simulation Lab</h2>
          <p className="text-xs text-muted">
            Inject synthetic production faults into the demo shop container to test real-time detection and RCA.
          </p>
        </div>
        <div className="flex items-center gap-3 flex-shrink-0">
          <button
            onClick={stopAllFaults}
            className="px-3.5 py-2 bg-surface-2 border border-border text-crit hover:bg-crit/15 font-semibold text-xs rounded-control flex items-center gap-1.5 transition-colors"
          >
            <PowerOff className="w-3.5 h-3.5" />
            <span>Stop All Faults</span>
          </button>
          <button
            onClick={handleResetDetector}
            className="px-3.5 py-2 bg-surface-2 border border-border text-muted hover:text-text hover:bg-surface-2 font-semibold text-xs rounded-control flex items-center gap-1.5 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Reset Detector</span>
          </button>
        </div>
      </div>

      {/* Guided Scenario Live Centerpiece Card */}
      <div className="incident-card p-5 border-ai/40 bg-surface/90">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-4">
          <div>
            <div className="flex items-center gap-2 text-ai font-bold text-sm">
              <Sparkles className="w-4 h-4" />
              <span>Guided Live Demo Scenario</span>
            </div>
            <p className="text-xs text-muted">
              End-to-end automated simulation: Bad deploy → Window Anomaly → Incident Open → AI RCA → Rollback.
            </p>
          </div>
          {scenarioStep === 0 ? (
            <button
              onClick={startGuidedScenario}
              className="px-4 py-2 bg-ai text-bg font-bold rounded-control text-xs flex items-center gap-1.5 shadow-glow hover:bg-ai/90"
            >
              <PlaySquare className="w-4 h-4" />
              <span>Launch Guided Scenario</span>
            </button>
          ) : (
            <button
              onClick={endGuidedScenario}
              className="px-4 py-2 bg-ok text-bg font-bold rounded-control text-xs flex items-center gap-1.5"
            >
              <CheckCircle2 className="w-4 h-4" />
              <span>Complete / Reset Scenario</span>
            </button>
          )}
        </div>

        {/* 6-Step Automated Stepper */}
        <div className="grid grid-cols-2 md:grid-cols-6 gap-2 pt-2">
          {[
            { step: 1, label: '1. Inject', desc: 'Deploy v1.4.2 bug' },
            { step: 2, label: '2. Detect', desc: 'Window anomaly > th' },
            { step: 3, label: '3. Incident', desc: 'Incident created' },
            { step: 4, label: '4. AI Investigate', desc: 'Tool reasoning' },
            { step: 5, label: '5. Root Cause', desc: 'Bad deploy identified' },
            { step: 6, label: '6. Recover', desc: 'Rollback & resolve' },
          ].map((st) => {
            const isCompleted = scenarioStep > st.step || scenarioStep === 6;
            const isCurrent = scenarioStep === st.step;
            const stepElapsed =
              stepTimestamps[st.step] && scenarioStartTs
                ? Math.round((stepTimestamps[st.step] - scenarioStartTs) / 1000)
                : null;

            return (
              <div
                key={st.step}
                className={`p-3 rounded-control border text-xs transition-all ${
                  isCurrent
                    ? 'border-ai bg-ai/15 shadow-glow'
                    : isCompleted
                    ? 'border-ok/40 bg-ok/10 text-text'
                    : 'border-border bg-surface-2/40 text-muted'
                }`}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="font-bold">{st.label}</span>
                  {stepElapsed !== null && (
                    <span className="font-mono text-[10px] text-muted">{stepElapsed}s</span>
                  )}
                </div>
                <p className="text-[11px] truncate opacity-80">{st.desc}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* 6 Fault Injection Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {faults.map((fault) => {
          const Icon = getFaultIcon(fault.name);
          const symptoms = getExpectedSymptoms(fault.name);

          return (
            <div
              key={fault.name}
              className={`incident-card p-5 flex flex-col justify-between transition-all ${
                fault.active
                  ? 'border-crit/60 bg-crit/10 shadow-[0_0_20px_rgba(248,113,113,0.15)]'
                  : 'hover:border-primary/40'
              }`}
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2.5">
                    <div
                      className={`p-2 rounded-control ${
                        fault.active
                          ? 'bg-crit/20 text-crit border border-crit/40'
                          : 'bg-surface-2 text-muted border border-border'
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <h3 className="font-bold text-sm text-text font-mono capitalize">
                      {fault.name.replace('_', ' ')}
                    </h3>
                  </div>

                  {/* Switch */}
                  <button
                    onClick={() => toggleFault(fault.name, fault.active)}
                    className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none ${
                      fault.active ? 'bg-crit' : 'bg-surface-2 border border-border'
                    }`}
                    role="switch"
                    aria-checked={fault.active}
                    aria-label={`Toggle fault ${fault.name}`}
                  >
                    <span
                      aria-hidden="true"
                      className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-text shadow ring-0 transition duration-200 ease-in-out ${
                        fault.active ? 'translate-x-5 bg-white' : 'translate-x-0'
                      }`}
                    />
                  </button>
                </div>

                <p className="text-xs text-text/90 font-medium mb-3">{fault.description}</p>

                <div className="p-2.5 rounded bg-surface-2/60 border border-border text-[11px] text-muted space-y-1 mb-4">
                  <span className="font-semibold text-text uppercase text-[9px]">Expected Symptoms:</span>
                  <p>{symptoms}</p>
                </div>
              </div>

              {/* Auto-revert dropdown */}
              <div className="flex items-center justify-between text-xs text-muted pt-3 border-t border-border/60">
                <span className="flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5" />
                  <span>Auto-revert:</span>
                </span>
                <select
                  value={autoRevertSec[fault.name] || 120}
                  onChange={(e) =>
                    setAutoRevertSec((prev) => ({
                      ...prev,
                      [fault.name]: Number(e.target.value),
                    }))
                  }
                  disabled={fault.active}
                  className="bg-surface-2 border border-border rounded px-2 py-1 text-xs text-text focus:outline-none disabled:opacity-50"
                >
                  <option value={60}>60s (1m)</option>
                  <option value={120}>120s (2m)</option>
                  <option value={180}>180s (3m)</option>
                  <option value={300}>300s (5m)</option>
                </select>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
