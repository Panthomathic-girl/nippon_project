import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = {
  children: ReactNode;
};

type State = {
  hasError: boolean;
};

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Frontend render error", error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#0E1726] px-6 py-8 text-ink">
          <div className="mx-auto max-w-3xl rounded-[28px] border border-[#24334A] bg-[#121B2A]/90 p-8 shadow-panel">
            <div className="text-3xl font-semibold">Something went wrong in the UI</div>
            <p className="mt-3 text-lg text-mist">
              Refresh the page once. If it still happens, the browser console will now show the exact error instead of a blank screen.
            </p>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
