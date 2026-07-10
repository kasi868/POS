/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        ground:  '#12100E',
        surface: '#1B1815',
        raised:  '#232019',
        hair:    '#2E2A24',
        hairsoft:'#241F1A',
        bone:    '#F5EFE6',
        dim:     '#A69C8C',
        mute:    '#6E655A',
        amber:   '#FFB020',
        amberdim:'#8A5F12',
        ok:      '#4ADE80',
        danger:  '#F87171',
        info:    '#60A5FA',
        violet:  '#A78BFA',
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'monospace'],
      },
      borderRadius: { panel: '14px', card: '12px', ctl: '9px' },
    },
  },
  plugins: [],
}
