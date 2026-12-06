/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        paper: '#F1F2EC',
        ink: '#17201C',
        ink2: '#46514B',
        ink3: '#5A655F',
        rule: '#D3D7CD',
        rule2: '#B9BFB4',
        rule3: '#9AA39D',
        accent: '#0A6652',
        accentDeep: '#074A3B',
        tint: '#DCEBE4',
        well: '#E6E9E0',
        mute: '#87918A',
        hl: '#F3D35B',
        plum: '#8C2B4A',
      },
      fontFamily: {
        serif: ['"Newsreader Variable"', 'Newsreader', 'Georgia', 'serif'],
        sans: ['"Public Sans Variable"', '"Public Sans"', 'system-ui', '-apple-system', '"Segoe UI"', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'Menlo', 'monospace'],
      },
      maxWidth: { col: '820px' },
    },
  },
  plugins: [],
}
