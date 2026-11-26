import { Component, ErrorInfo, ReactNode } from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
    error: null,
  };

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('Uncaught error in UI component tree:', error, errorInfo);
  }

  private handleRetry = () => {
    this.setState({ hasError: false, error: null });
    window.location.reload();
  };

  public render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-[400px] flex items-center justify-center p-6">
          <div className="bg-surface rounded-2xl border border-crit/40 p-8 max-w-lg w-full text-center space-y-4 shadow-xl">
            <div className="w-14 h-14 rounded-full bg-crit/20 text-crit mx-auto flex items-center justify-center">
              <AlertTriangle className="w-7 h-7" />
            </div>
            <h2 className="text-xl font-bold text-text">Dashboard Render Error</h2>
            <p className="text-sm text-muted">
              An unexpected client runtime exception occurred while rendering this view.
            </p>
            {this.state.error?.message && (
              <div className="p-3 rounded-lg bg-surface-2 border border-border text-left font-mono text-xs text-crit overflow-x-auto">
                {this.state.error.message}
              </div>
            )}
            <button
              onClick={this.handleRetry}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary hover:bg-primary/90 text-white text-sm font-semibold transition-colors shadow-sm"
            >
              <RotateCcw className="w-4 h-4" /> Reload View
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
