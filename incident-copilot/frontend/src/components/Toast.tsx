import React, { createContext, useContext, useState, useCallback, ReactNode } from 'react';
import { CheckCircle2, AlertTriangle, AlertOctagon, Info, X } from 'lucide-react';
import { useWebSocket } from '../hooks/useWebSocket';

export interface ToastMessage {
  id: string;
  type: 'info' | 'success' | 'warn' | 'error';
  title: string;
  description?: string;
  message?: string;
  duration?: number;
}

interface ToastContextType {
  addToast: (toast: Omit<ToastMessage, 'id'>) => void;
  removeToast: (id: string) => void;
}

const ToastContext = createContext<ToastContextType | null>(null);

export const ToastProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback(
    (t: Omit<ToastMessage, 'id'>) => {
      const id = `${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
      const duration = t.duration || 5000;
      const newToast: ToastMessage = { ...t, id };
      setToasts((prev) => [...prev, newToast]);

      setTimeout(() => {
        removeToast(id);
      }, duration);
    },
    [removeToast]
  );

  // Auto-subscribe to high-priority incident events for toasts
  useWebSocket('*', (event) => {
    if (event.type === 'incident_opened') {
      addToast({
        type: 'error',
        title: `Incident #${event.data.incident_id || ''} Opened`,
        description: event.data.title || 'Anomaly detector identified an incident.',
      });
    } else if (event.type === 'incident_closed') {
      addToast({
        type: 'success',
        title: `Incident #${event.data.incident_id || ''} Resolved`,
        description: 'Quiet windows observed; incident closed automatically.',
      });
    } else if (event.type === 'rca_completed') {
      addToast({
        type: 'info',
        title: `RCA Completed for Incident #${event.data.incident_id || ''}`,
        description: `Classified as ${event.data.category || 'unknown'} (confidence: ${Math.round((event.data.confidence || 0) * 100)}%)`,
      });
    }
  });

  return (
    <ToastContext.Provider value={{ addToast, removeToast }}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full pointer-events-none">
        {toasts.map((toast) => {
          let borderCls = 'border-border bg-surface text-text';
          let Icon = Info;
          if (toast.type === 'error') {
            borderCls = 'border-crit/50 bg-crit/15 text-crit';
            Icon = AlertOctagon;
          } else if (toast.type === 'success') {
            borderCls = 'border-ok/50 bg-ok/15 text-ok';
            Icon = CheckCircle2;
          } else if (toast.type === 'warn') {
            borderCls = 'border-warn/50 bg-warn/15 text-warn';
            Icon = AlertTriangle;
          }

          return (
            <div
              key={toast.id}
              className={`pointer-events-auto p-3.5 rounded-card border shadow-card flex items-start gap-3 backdrop-blur-md animate-slideIn ${borderCls}`}
            >
              <Icon className="w-5 h-5 flex-shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <h4 className="text-sm font-semibold leading-tight">{toast.title}</h4>
                {(toast.description || toast.message) && (
                  <p className="text-xs text-text/80 mt-1 line-clamp-2">{toast.description || toast.message}</p>
                )}
              </div>
              <button
                onClick={() => removeToast(toast.id)}
                className="text-muted hover:text-text p-1 rounded hover:bg-surface-2"
                aria-label="Dismiss toast"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
};

export const ToastContainer: React.FC = () => null;

export const useToast = () => {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
};
