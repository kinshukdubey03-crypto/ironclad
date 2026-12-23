import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}
interface State {
  error: Error | null;
}

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("IRONCLAD UI error", error, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.error) {
      return (
        <div className="login-shell">
          <div className="card login-card" role="alert">
            <h1>The dashboard hit an error</h1>
            <p className="muted">{this.state.error.message}</p>
            <p className="faint small">
              The API is unaffected. Reload the page to continue.
            </p>
            <button className="btn primary mt1" onClick={() => window.location.reload()}>
              Reload
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
