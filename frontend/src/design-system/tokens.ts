// Mirror of tokens.css for TS consumers. Keep both files in sync.
export const tokens = {
  color: {
    canvas: '#f7f8fa',
    panel: '#ffffff',
    panelMuted: '#f1f3f6',
    textPrimary: '#1a1d21',
    textSecondary: '#55606b',
    borderDefault: '#e3e6ea',
    borderStrong: '#c9cfd6',
    accentPrimary: '#2f4f9e',
    accentPrimaryHover: '#27448a',
    accentContrast: '#ffffff',
    statusSuccess: '#2f7d46',
    statusWarning: '#935f00',
    statusError: '#b23b3b',
    statusInfo: '#2c5f8a',
  },
  radius: { control: '6px', panel: '10px' },
  font: {
    sans: '"Inter", "Segoe UI", system-ui, sans-serif',
    mono: 'ui-monospace, "Cascadia Mono", "Consolas", monospace',
  },
} as const;

export type Tokens = typeof tokens;
