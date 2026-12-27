import { Component, Fragment, type ErrorInfo, type ReactNode } from 'react';
import { Box, Button, Typography } from '@mui/material';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Route-level error boundary (slice doc decision 12): an error card with
 * "Try again" that remounts the route (children unmount while the card shows,
 * so clearing the error mounts them fresh). Logging is console-only — no
 * remote reporting (G-1). Class component: getDerivedStateFromError has no
 * hook equivalent.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Redaction (slice doc security): error + component stack only — never
    // response bodies or user content (mirrors 0b decision 15).
    console.error('[tutor] route render error:', error, info.componentStack);
  }

  private handleRetry = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    if (this.state.error !== null) {
      return (
        <Box role="alert" data-testid="error-card" sx={{ p: 4, textAlign: 'center' }}>
          <Typography variant="h5" sx={{ mb: 1 }}>
            Something went wrong on this page.
          </Typography>
          <Typography sx={{ mb: 2 }}>Your work is safe. Try rendering the page again.</Typography>
          <Button variant="outlined" onClick={this.handleRetry}>
            Try again
          </Button>
        </Box>
      );
    }
    return <Fragment>{this.props.children}</Fragment>;
  }
}
