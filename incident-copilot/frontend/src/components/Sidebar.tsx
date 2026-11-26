import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  AlertTriangle,
  FileText,
  Boxes,
  PlaySquare,
  BarChart3,
  Settings,
  Info,
  ShieldAlert,
  X,
} from 'lucide-react';
import { useLiveStore } from '../hooks/useLiveStore';

interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ isOpen, onClose }) => {
  const { openIncidents } = useLiveStore();
  const openCount = openIncidents.length;

  const navItems = [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    {
      to: '/incidents',
      label: 'Incidents',
      icon: AlertTriangle,
      badge: openCount > 0 ? openCount : undefined,
    },
    { to: '/logs', label: 'Log Explorer', icon: FileText },
    { to: '/templates', label: 'Templates', icon: Boxes },
    { to: '/demo', label: 'Demo Control', icon: PlaySquare },
    { to: '/evaluation', label: 'Evaluation', icon: BarChart3 },
    { to: '/settings', label: 'Settings', icon: Settings },
    { to: '/about', label: 'About', icon: Info },
  ];

  const content = (
    <div className="flex flex-col h-full bg-surface border-r border-border select-none">
      {/* Brand Header */}
      <div className="h-16 flex items-center justify-between px-4 border-b border-border">
        <NavLink to="/" className="flex items-center gap-3 group" onClick={onClose}>
          <div className="w-9 h-9 rounded-control bg-primary/20 border border-primary/40 flex items-center justify-center text-primary group-hover:scale-105 transition-transform">
            <ShieldAlert className="w-5 h-5 animate-pulse" />
          </div>
          <div className="flex flex-col">
            <span className="font-bold text-sm tracking-wide text-text leading-tight">
              Incident Copilot
            </span>
            <span className="text-[10px] text-muted tracking-wider uppercase">
              Autonomous SRE
            </span>
          </div>
        </NavLink>
        <button
          onClick={onClose}
          className="sm:hidden p-1.5 text-muted hover:text-text rounded-control hover:bg-surface-2"
          aria-label="Close sidebar"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 py-4 px-2 space-y-1 overflow-y-auto">
        {navItems.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            onClick={onClose}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-control text-sm font-medium transition-colors ${
                isActive
                  ? 'bg-primary/15 text-primary border border-primary/30'
                  : 'text-muted hover:text-text hover:bg-surface-2'
              }`
            }
          >
            <item.icon className="w-4 h-4 flex-shrink-0" />
            <span className="flex-1 truncate">{item.label}</span>
            {item.badge !== undefined && (
              <span className="px-1.5 py-0.5 text-[11px] font-bold rounded-full bg-crit/20 text-crit border border-crit/40">
                {item.badge}
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      {/* Footer Info */}
      <div className="p-3 border-t border-border text-[11px] text-muted flex items-center justify-between">
        <span>v1.0.0-rc</span>
        <span className="px-1.5 py-0.5 rounded bg-surface-2 text-[10px]">Docker Stack</span>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop / Tablet Sidebar (Hidden on mobile <640px) */}
      <aside className="hidden sm:block w-16 lg:w-60 flex-shrink-0 transition-all duration-200 z-30">
        <div className="fixed inset-y-0 left-0 w-16 lg:w-60">{content}</div>
      </aside>

      {/* Mobile Drawer Overlay */}
      {isOpen && (
        <div className="sm:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={onClose}
            aria-hidden="true"
          />
          <div className="relative w-64 max-w-[80vw] h-full shadow-2xl z-10">{content}</div>
        </div>
      )}
    </>
  );
};
