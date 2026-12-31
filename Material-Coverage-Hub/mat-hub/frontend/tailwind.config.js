/** Same palette/config as the original single-file hub. */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,jsx}'],
  safelist: ['pl-4', 'pl-6', 'pl-8'], // dynamic BOM-level indent: pl-${min(8, lvl*2)}
  theme: {
    extend: {
      colors: { slate: { 850: '#141c2e', 925: '#0c1220', 950: '#070b14' } },
    },
  },
  plugins: [],
};
