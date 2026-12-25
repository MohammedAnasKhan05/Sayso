/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        display: ['Unbounded', 'Manrope', 'system-ui', 'sans-serif'],
        sans: ['Manrope', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
      },
      colors: {
        cream: '#F4EBDD',
        paper: '#FAF4EA',
        warm: '#EED4AC',
        ink: '#0D0B09',
        espresso: '#5A4434',
        muted: '#B9A78D',
        accent: {
          DEFAULT: '#2EA334',
          dark: '#228127',
          soft: '#DCEFD9',
        },
        danger: {
          DEFAULT: '#B43227',
          soft: '#F5DFDC',
        },
      },
      borderRadius: {
        panel: '14px',
        control: '10px',
      },
      keyframes: {
        'pulse-ring': {
          '0%': { transform: 'scale(1)', opacity: '0.45' },
          '100%': { transform: 'scale(1.5)', opacity: '0' },
        },
        'fade-in-up': {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'skeleton-sweep': {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
        'knob-squash-right': {
          '0%': { transform: 'translateX(0px) scaleX(1) scaleY(1)' },
          '38%': { transform: 'translateX(8px) scaleX(1.38) scaleY(0.84)' },
          '100%': { transform: 'translateX(20px) scaleX(1) scaleY(1)' },
        },
        'knob-squash-left': {
          '0%': { transform: 'translateX(20px) scaleX(1) scaleY(1)' },
          '38%': { transform: 'translateX(12px) scaleX(1.38) scaleY(0.84)' },
          '100%': { transform: 'translateX(0px) scaleX(1) scaleY(1)' },
        },
      },
      animation: {
        'pulse-ring': 'pulse-ring 1.9s cubic-bezier(0.22, 1, 0.36, 1) infinite',
        'pulse-ring-delay': 'pulse-ring 1.9s cubic-bezier(0.22, 1, 0.36, 1) 0.65s infinite',
        'fade-in-up': 'fade-in-up 0.3s cubic-bezier(0.22, 1, 0.36, 1) both',
        'skeleton-sweep': 'skeleton-sweep 1.5s ease-in-out infinite',
        'knob-squash-right': 'knob-squash-right 0.36s cubic-bezier(0.22, 1, 0.36, 1) forwards',
        'knob-squash-left': 'knob-squash-left 0.36s cubic-bezier(0.22, 1, 0.36, 1) forwards',
      },
    },
  },
  plugins: [],
}
