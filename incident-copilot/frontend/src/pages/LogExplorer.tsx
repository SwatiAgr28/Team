import React, { useState, useEffect, useCallback } from 'react';
import {
  Search,
  Play,
  Pause,
  X,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { api } from '../api/client';
import type { LogItem } from '../api/types';
import { LevelBadge } from '../components/Badge';
import { TableSkeleton } from '../components/Skeleton';
import { formatDateTime, formatUtcIso } from '../lib/format';
import { useWebSocket } from '../hooks/useWebSocket';

export const LogExplorerPage: React.FC = () => {
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isPaused, setIsPaused] = useState<boolean>(false);
  const [selectedLog, setSelectedLog] = useState<LogItem | null>(null);

  // Filters
  const [level, setLevel] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [templateId, setTemplateId] = useState<string>('');
  const [page, setPage] = useState<number>(0);
  const pageSize = 50;

  const loadLogs = useCallback(async () => {
    setIsLoading(true);
    try {
      const res = await api.searchLogs({
        level: level || undefined,
        q: searchQuery || undefined,
        template_id: templateId ? Number(templateId) : undefined,
        limit: pageSize,
        offset: page * pageSize,
      });
      setLogs(res.items);
      setTotal(res.total);
    } catch {
      //
    } finally {
      setIsLoading(false);
    }
  }, [level, searchQuery, templateId, pageSize, page]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  // Live streaming logs if not paused
  useWebSocket('log_rate', () => {
    if (!isPaused && page === 0 && !searchQuery && !level && !templateId) {
      // Auto-refresh head on new logs when on first page with no filters
      api.searchLogs({ limit: pageSize, offset: 0 }).then((res) => {
        setLogs(res.items);
        setTotal(res.total);
      }).catch(() => {});
    }
  });

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(0);
    loadLogs();
  };

  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="p-4 sm:p-6 space-y-6 max-w-7xl mx-auto">
      {/* Search & Filter Header Bar */}
      <div className="incident-card p-4 space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-text">Application Log Stream Explorer</h2>
            <p className="text-xs text-muted">
              Live Drain3 clustered application logs with parameterized token extraction
            </p>
          </div>

          <div className="flex items-center gap-3">
            {/* Live tail pause toggle */}
            <button
              onClick={() => setIsPaused(!isPaused)}
              className={`px-3 py-1.5 rounded-control text-xs font-semibold flex items-center gap-1.5 border transition-colors ${
                isPaused
                  ? 'bg-warn/15 text-warn border-warn/40'
                  : 'bg-ok/15 text-ok border-ok/40'
              }`}
            >
              {isPaused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
              <span>{isPaused ? 'Resume Live Stream' : 'Pause Live Stream'}</span>
            </button>
          </div>
        </div>

        {/* Filter Controls */}
        <form onSubmit={handleSearchSubmit} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          {/* Substring Search */}
          <div className="sm:col-span-2 relative">
            <Search className="w-4 h-4 text-muted absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search message text (press Enter)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text placeholder-muted focus:outline-none focus:border-primary"
            />
          </div>

          {/* Level Filter */}
          <div>
            <select
              value={level}
              onChange={(e) => {
                setLevel(e.target.value);
                setPage(0);
              }}
              className="w-full px-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text focus:outline-none focus:border-primary"
            >
              <option value="">All Levels</option>
              <option value="INFO">INFO</option>
              <option value="WARNING">WARNING</option>
              <option value="ERROR">ERROR</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
          </div>

          {/* Template ID Filter */}
          <div>
            <input
              type="number"
              placeholder="Filter Template ID..."
              value={templateId}
              onChange={(e) => {
                setTemplateId(e.target.value);
                setPage(0);
              }}
              className="w-full px-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text placeholder-muted focus:outline-none focus:border-primary"
            />
          </div>
        </form>
      </div>

      {/* Virtualized/Paginated Log Stream Table */}
      <div className="incident-card overflow-hidden">
        {isLoading ? (
          <div className="p-6">
            <TableSkeleton rows={8} />
          </div>
        ) : logs.length === 0 ? (
          <div className="p-12 text-center text-xs text-muted">
            No log records found matching the specified filters.
          </div>
        ) : (
          <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-surface-2 border-b border-border z-10">
                <tr className="text-[10px] font-semibold text-muted uppercase tracking-wider">
                  <th className="py-2.5 px-3">Time</th>
                  <th className="py-2.5 px-3">Level</th>
                  <th className="py-2.5 px-3">Template</th>
                  <th className="py-2.5 px-3">Message</th>
                  <th className="py-2.5 px-3 text-right">Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40 font-mono text-[11px] text-text">
                {logs.map((log) => (
                  <tr
                    key={log.id}
                    onClick={() => setSelectedLog(log)}
                    className="hover:bg-surface-2 cursor-pointer transition-colors"
                  >
                    <td
                      className="py-2 px-3 text-muted whitespace-nowrap text-[10px]"
                      title={formatUtcIso(log.ts)}
                    >
                      {formatDateTime(log.ts)}
                    </td>
                    <td className="py-2 px-3 whitespace-nowrap">
                      <LevelBadge level={log.level} />
                    </td>
                    <td className="py-2 px-3 whitespace-nowrap">
                      <span className="px-1.5 py-0.5 rounded text-[10px] bg-primary/15 text-primary border border-primary/30">
                        #{log.template_id}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-text/90 truncate max-w-xl">
                      {log.message}
                    </td>
                    <td className="py-2 px-3 text-right text-muted whitespace-nowrap">
                      {log.latency_ms !== null ? `${log.latency_ms} ms` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Bar */}
        {total > pageSize && (
          <div className="p-3 border-t border-border flex items-center justify-between text-xs text-muted">
            <span>
              Showing {page * pageSize + 1}–{Math.min((page + 1) * pageSize, total)} of {total}
            </span>
            <div className="flex items-center gap-2">
              <button
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                className="p-1 rounded bg-surface-2 border border-border disabled:opacity-40 hover:text-text"
                aria-label="Previous page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="font-mono">
                {page + 1} / {totalPages}
              </span>
              <button
                disabled={page + 1 >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="p-1 rounded bg-surface-2 border border-border disabled:opacity-40 hover:text-text"
                aria-label="Next page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Log Detail Drawer */}
      {selectedLog && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setSelectedLog(null)}
          />
          <div className="relative w-full max-w-xl h-full bg-surface border-l border-border shadow-2xl p-6 overflow-y-auto space-y-6 z-10">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <LevelBadge level={selectedLog.level} />
                <h3 className="font-bold text-base text-text">Log Record #{selectedLog.id}</h3>
              </div>
              <button
                onClick={() => setSelectedLog(null)}
                className="p-1.5 text-muted hover:text-text rounded hover:bg-surface-2"
                aria-label="Close drawer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-4 text-xs font-mono">
              <div>
                <span className="text-muted block text-[10px] uppercase font-sans font-semibold mb-1">
                  Full Raw Message
                </span>
                <div className="p-3 bg-bg border border-border rounded-control text-text whitespace-pre-wrap break-all">
                  {selectedLog.message}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div className="p-3 bg-surface-2 rounded-control border border-border">
                  <span className="text-muted block text-[10px] uppercase font-sans font-semibold mb-1">
                    Timestamp
                  </span>
                  <span className="text-text">{formatDateTime(selectedLog.ts)}</span>
                  <span className="block text-muted text-[10px] mt-0.5">{selectedLog.ts}</span>
                </div>

                <div className="p-3 bg-surface-2 rounded-control border border-border">
                  <span className="text-muted block text-[10px] uppercase font-sans font-semibold mb-1">
                    Drain3 Template ID
                  </span>
                  <span className="text-primary font-bold">#{selectedLog.template_id}</span>
                </div>
              </div>

              {selectedLog.path && (
                <div className="p-3 bg-surface-2 rounded-control border border-border space-y-1">
                  <span className="text-muted block text-[10px] uppercase font-sans font-semibold">
                    HTTP Request Details
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="text-accent-cyan font-bold">{selectedLog.method}</span>
                    <span className="text-text">{selectedLog.path}</span>
                    <span className="text-muted">Status: {selectedLog.status}</span>
                    <span className="text-muted">Latency: {selectedLog.latency_ms} ms</span>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
