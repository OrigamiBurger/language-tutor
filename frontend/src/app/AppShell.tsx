import { Link, Outlet } from '@tanstack/react-router';
import { AppBar, Box, Toolbar, Typography } from '@mui/material';
import type { MouseEvent } from 'react';
import { ErrorBoundary } from './ErrorBoundary';
import { APP_NAME } from './meta';
import { ModelStatusChip } from './ModelStatusChip';
import { ThemeToggle } from './ThemeToggle';
import './layout.css';

interface NavItem {
  to: string;
  label: string;
  /** Home must not stay "active" on every path (fuzzy prefix matching). */
  exact?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Home', exact: true },
  { to: '/books', label: 'Textbook' },
  { to: '/history', label: 'History' },
  { to: '/progress', label: 'Progress' },
  { to: '/profile', label: 'Profile & Memory' },
  { to: '/settings', label: 'Settings' },
];

function focusMain(event: MouseEvent<HTMLAnchorElement>): void {
  // jsdom-safe skip link (slice doc keyboard paths): move focus
  // programmatically instead of relying on hash navigation.
  event.preventDefault();
  document.getElementById('main-content')?.focus();
}

/**
 * App layout (slice doc UI and state): skip link → AppBar with the six nav
 * items and, right, ThemeToggle + ModelStatusChip → <main> outlet wrapped in
 * the ErrorBoundary. Desktop-only (COMPAT-2, ≥ 1024 px): no responsive drawer.
 */
export function AppShell() {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
      <a className="skip-link" href="#main-content" onClick={focusMain}>
        Skip to content
      </a>
      <AppBar position="static">
        <Toolbar sx={{ gap: 1 }}>
          <Typography variant="h6" component="div" sx={{ flexGrow: 1 }}>
            {APP_NAME}
          </Typography>
          <Box component="nav" aria-label="Main navigation" sx={{ display: 'flex', gap: 0.5 }}>
            {NAV_ITEMS.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="nav-link"
                activeOptions={item.exact === true ? { exact: true } : undefined}
              >
                {item.label}
              </Link>
            ))}
          </Box>
          <ThemeToggle />
          <ModelStatusChip />
        </Toolbar>
      </AppBar>
      <Box component="main" id="main-content" tabIndex={-1} sx={{ flex: 1, p: 3 }}>
        <ErrorBoundary>
          <Outlet />
        </ErrorBoundary>
      </Box>
    </Box>
  );
}
