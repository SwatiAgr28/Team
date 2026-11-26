import React, { useState, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { TemplateItem } from '../api/types';
import { formatNumber, formatRelativeTime, formatDateTime } from '../lib/format';
import { LevelBadge } from '../components/Badge';
import { TableSkeleton } from '../components/Skeleton';
import { EmptyState } from '../components/EmptyState';
import { Layers, ArrowUpDown, Search, RefreshCw, ExternalLink, Sparkles } from 'lucide-react';

export const TemplatesPage: React.FC = () => {
  const [sort, setSort] = useState<'count' | 'recent' | 'new'>('count');
  const [search, setSearch] = useState('');

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['templates', sort],
    queryFn: () => api.getTemplates({ sort, limit: 100 }),
    refetchInterval: 10000,
  });

  const filteredTemplates = useMemo(() => {
    const list = data?.items || [];
    if (!search.trim()) return list;
    const q = search.toLowerCase();
    return list.filter(
      (t) =>
        t.template.toLowerCase().includes(q) ||
        String(t.id).includes(q) ||
        t.level_hint.toLowerCase().includes(q)
    );
  }, [data?.items, search]);

  // Highlights <ID>, <NUM>, <MS>, <IP>, <*>, etc.
  const renderTemplatePattern = (text: string) => {
    const parts = text.split(/(<[^>]+>)/g);
    return (
      <span className="font-mono text-xs sm:text-sm text-text break-words">
        {parts.map((part, i) => {
          if (part.startsWith('<') && part.endsWith('>')) {
            return (
              <span
                key={i}
                className="inline-block px-1.5 py-0.5 mx-0.5 rounded bg-accent-cyan/15 text-accent-cyan border border-accent-cyan/30 text-[11px] font-semibold"
              >
                {part}
              </span>
            );
          }
          return <span key={i}>{part}</span>;
        })}
      </span>
    );
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-text">Drain3 Log Templates</h1>
            <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-primary/20 text-primary border border-primary/30">
              {data ? `${data.total} total` : '...'}
            </span>
          </div>
          <p className="text-sm text-muted mt-1">
            Real-time streaming log parsing via Drain3 online tree clustering with token parameterization.
          </p>
        </div>

        <button
          onClick={() => refetch()}
          disabled={isFetching}
          className="self-start sm:self-auto inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-surface border border-border text-sm font-medium text-text hover:bg-surface-2 transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {/* Filter and Sort Toolbar */}
      <div className="bg-surface rounded-xl p-4 border border-border flex flex-col md:flex-row items-center justify-between gap-4">
        {/* Search Input */}
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 text-muted absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter templates or IDs..."
            className="w-full pl-9 pr-3 py-1.5 rounded-lg bg-surface-2 border border-border text-sm text-text placeholder-muted focus:outline-none focus:border-primary"
          />
        </div>

        {/* Sort Controls */}
        <div className="flex items-center gap-2 w-full md:w-auto justify-end">
          <span className="text-xs font-medium text-muted flex items-center gap-1 mr-1">
            <ArrowUpDown className="w-3.5 h-3.5" /> Sort by:
          </span>
          <div className="inline-flex rounded-lg bg-surface-2 p-1 border border-border">
            <button
              onClick={() => setSort('count')}
              className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
                sort === 'count'
                  ? 'bg-primary text-white shadow-sm'
                  : 'text-muted hover:text-text'
              }`}
            >
              Frequency
            </button>
            <button
              onClick={() => setSort('recent')}
              className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
                sort === 'recent'
                  ? 'bg-primary text-white shadow-sm'
                  : 'text-muted hover:text-text'
              }`}
            >
              Last Seen
            </button>
            <button
              onClick={() => setSort('new')}
              className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
                sort === 'new'
                  ? 'bg-primary text-white shadow-sm'
                  : 'text-muted hover:text-text'
              }`}
            >
              Newest
            </button>
          </div>
        </div>
      </div>

      {/* Templates Table */}
      <div className="bg-surface rounded-xl border border-border overflow-hidden">
        {isLoading ? (
          <div className="p-4">
            <TableSkeleton rows={8} />
          </div>
        ) : filteredTemplates.length === 0 ? (
          <EmptyState
            icon={Layers}
            title={search ? 'No matching templates' : 'No templates extracted'}
            description={
              search
                ? `No templates matched the query "${search}". Try clearing the filter.`
                : 'No log templates have been parsed yet. Ensure demo_app is running and emitting logs.'
            }
            action={
              search
                ? {
                    label: 'Clear search',
                    onClick: () => setSearch(''),
                  }
                : undefined
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-surface-2/60 text-xs font-semibold text-muted uppercase tracking-wider border-b border-border">
                <tr>
                  <th className="py-3 px-4 w-16">ID</th>
                  <th className="py-3 px-4">Template Pattern</th>
                  <th className="py-3 px-4 w-24">Level</th>
                  <th className="py-3 px-4 w-28 text-right">Count</th>
                  <th className="py-3 px-4 w-36">First Seen</th>
                  <th className="py-3 px-4 w-36">Last Seen</th>
                  <th className="py-3 px-4 w-28 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredTemplates.map((item: TemplateItem) => (
                  <tr
                    key={item.id}
                    className="hover:bg-surface-2/50 transition-colors group"
                  >
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-muted">
                      #{item.id}
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        {item.is_new && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-bold bg-accent-cyan/20 text-accent-cyan border border-accent-cyan/40">
                            <Sparkles className="w-2.5 h-2.5" /> NEW
                          </span>
                        )}
                        {renderTemplatePattern(item.template)}
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <LevelBadge level={item.level_hint || 'INFO'} />
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-medium text-text">
                      {formatNumber(item.count)}
                    </td>
                    <td className="py-3 px-4 text-xs text-muted">
                      <span title={formatDateTime(item.first_seen)}>
                        {formatRelativeTime(item.first_seen)}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-xs text-muted">
                      <span title={formatDateTime(item.last_seen)}>
                        {formatRelativeTime(item.last_seen)}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <Link
                        to={`/logs?template_id=${item.id}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:text-primary/80 transition-colors"
                      >
                        Logs <ExternalLink className="w-3 h-3" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
