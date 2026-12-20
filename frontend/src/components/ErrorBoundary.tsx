import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = { hasError: false };

  public static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  public componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Unhandled UI error:', error, info.componentStack);
  }

  public render(): ReactNode {
    if (this.state.hasError) {
      return (
        <main className="error-fallback" role="alert">
          <div className="error-fallback-card">
            <h1>Something went wrong</h1>
            <p>PDFMaster encountered an unexpected display error. Refresh the page to continue.</p>
            <button type="button" className="btn-primary" onClick={() => window.location.reload()}>
              Reload Page
            </button>
          </div>
        </main>
      );
    }

    return this.props.children;
  }
}
