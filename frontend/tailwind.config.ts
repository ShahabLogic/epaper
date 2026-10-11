import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        nastaliq: ['Nastaliq', 'serif'],
      },
      colors: {
        brand: { 50: '#eef7f1', 600: '#136f45', 700: '#0f5735', 800: '#0b3f27' },
      },
    },
  },
  plugins: [],
};
export default config;
