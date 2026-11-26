import type { Config } from 'tailwindcss';

const config: Config = {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0B1020',
        surface: '#121A2F',
        'surface-2': '#1A2440',
        border: '#26325A',
        text: '#E6EAF5',
        muted: '#8A94B8',
        primary: '#6C8CFF',
        'accent-cyan': '#22D3EE',
        ai: '#A78BFA',
        ok: '#34D399',
        warn: '#FBBF24',
        high: '#FB923C',
        crit: '#F87171',
      },
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'monospace'],
      },
      borderRadius: {
        card: '12px',
        control: '8px',
      },
      boxShadow: {
        card: '0 4px 24px rgba(0, 0, 0, 0.25)',
        glow: '0 0 16px rgba(167, 139, 250, 0.25)',
      },
    },
  },
  plugins: [],
};

export default config;
