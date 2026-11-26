import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Filter, AlertTriangle, ChevronLeft, ChevronRight } from 'lucide-react';
import { api } from '../api/client';
import type { IncidentItem } from '../api/types';
import { SeverityBadge, RCABadge } from '../components/Badge';
import { EmptyState } from '../components/EmptyState';
import { TableSkeleton } from '../components/Skeleton';
import { formatDateTime, formatDuration, formatRelativeTime, formatUtcIso } from '../lib/format';

export const IncidentsPage: React.FC = () => {
  const navigate = useNavigate();
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [severityFilter, setSeverityFilter] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [page, setPage] = useState<number>(0);
  const pageSize = 15;

  const loadIncidents = useCallback(async () => {
    setIsLoading(true);
    try {
      const res = await api.getIncidents({
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        limit: pageSize,
        offset: page * pageSize,
      });
      setIncidents(res.items);
      setTotal(res.total);
    } catch {
      // API error handled gracefully
    } finally {
      setIsLoading(false);
    }
  }, [statusFilter, severityFilter, page, pageSize]);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  // Client-side text filter on search query
  const filteredItems = incidents.filter((inc) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      inc.title.toLowerCase().includes(q) ||
      String(inc.id).includes(q) ||
      (inc.rca_mode && inc.rca_mode.toLowerCase().includes(q))
    );
  });

  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="p-4 sm:p-6 space-y-6 max-w-7xl mx-auto">
      {/* Page Header & Filter Bar */}
      <div className="incident-card p-4 space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-text">Incident Management & RCA History</h2>
            <p className="text-xs text-muted">
              Audit trail of detected anomalies, severity assessments, and root cause analyses
            </p>
          </div>
          <div className="text-xs text-muted">
            Total recorded: <strong className="text-text font-mono">{total}</strong> incidents
          </div>
        </div>

        {/* Filters Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {/* Text Search */}
          <div className="relative">
            <Search className="w-4 h-4 text-muted absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search title, ID, or root cause..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text placeholder-muted focus:outline-none focus:border-primary"
            />
          </div>

          {/* Status Filter */}
          <div className="flex items-center gap-2">
            <Filter className="w-4 h-4 text-muted flex-shrink-0" />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
              className="w-full px-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text focus:outline-none focus:border-primary"
            >
              <option value="">All Statuses</option>
              <option value="open">Open</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>

          {/* Severity Filter */}
          <div className="flex items-center gap-2">
            <select
              value={severityFilter}
              onChange={(e) => {
                setSeverityFilter(e.target.value);
                setPage(0);
              }}
              className="w-full px-3 py-1.5 bg-surface-2 border border-border rounded-control text-xs text-text focus:outline-none focus:border-primary"
            >
              <option value="">All Severities</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
          </div>
        </div>
      </div>

      {/* Incidents Table */}
      <div className="incident-card overflow-hidden">
        {isLoading ? (
          <div className="p-6">
            <TableSkeleton rows={6} />
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={AlertTriangle}
              title="No incidents found"
              description="No incidents match the selected filter criteria. Test detection by injecting a fault in Demo Control."
              action={{
                label: 'Go to Demo Control',
                onClick: () => navigate('/demo'),
              }}
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-2/60 text-[11px] font-semibold text-muted uppercase tracking-wider">
                  <th className="py-3 px-4">ID</th>
                  <th className="py-3 px-4">Title</th>
                  <th className="py-3 px-4">Severity</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Started</th>
                  <th className="py-3 px-4">Duration</th>
                  <th className="py-3 px-4">Peak Score</th>
                  <th className="py-3 px-4">Windows</th>
                  <th className="py-3 px-4">RCA Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60 text-xs text-text font-normal">
                {filteredItems.map((inc) => {
                  const durationSec = inc.ended_at
                    ? (new Date(inc.ended_at).getTime() - new Date(inc.started_at).getTime()) / 1000
                    : (Date.now() - new Date(inc.started_at).getTime()) / 1000;

                  return (
                    <tr
                      key={inc.id}
                      onClick={() => navigate(`/incidents/${inc.id}`)}
                      className="hover:bg-surface-2 cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4 font-mono font-semibold text-primary">#{inc.id}</td>
                      <td className="py-3 px-4 font-semibold text-text max-w-xs truncate">
                        {inc.title}
                      </td>
                      <td className="py-3 px-4">
                        <SeverityBadge severity={inc.severity} />
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`inline-flex px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                            inc.status === 'open'
                              ? 'bg-crit/15 text-crit border border-crit/40 animate-pulse'
                              : 'bg-ok/15 text-ok border border-ok/40'
                          }`}
                        >
                          {inc.status}
                        </span>
                      </td>
                      <td
                        className="py-3 px-4 text-muted whitespace-nowrap"
                        title={formatUtcIso(inc.started_at)}
                      >
                        {formatDateTime(inc.started_at)} ({formatRelativeTime(inc.started_at)})
                      </td>
                      <td className="py-3 px-4 font-mono text-muted whitespace-nowrap">
                        {formatDuration(durationSec)}
                      </td>
                      <td className="py-3 px-4 font-mono font-bold text-text">
                        {inc.peak_score.toFixed(3)}
                      </td>
                      <td className="py-3 px-4 font-mono text-muted">{inc.anomalous_windows}</td>
                      <td className="py-3 px-4">
                        <RCABadge status={inc.rca_status} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer */}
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
    </div>
  );
};
