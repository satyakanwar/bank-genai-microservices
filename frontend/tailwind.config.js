/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        navy: { 50: '#eef2f9', 100: '#d9e1f0', 600: '#1e3a6e', 700: '#162d57', 800: '#0f2244', 900: '#0a1730' },
        brand: { 500: '#2563eb', 600: '#1d4ed8' },
        teal: { 50: '#f0fdfa', 100: '#ccfbf1', 500: '#14b8a6', 600: '#0d9488', 700: '#0f766e' },
      },
      fontFamily: { sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'] },
      boxShadow: { card: '0 1px 2px rgba(15,34,68,0.06), 0 1px 3px rgba(15,34,68,0.08)' },
    },
  },
  plugins: [],
}
