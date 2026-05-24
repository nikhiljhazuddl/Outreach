/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        zuddl: {
          primary: '#320972',
          dark: '#1C0540',
          light: '#F7F3FF',
          accent1: '#5C16CC',
          accent2: '#AD7FF5',
          gray: '#667085',
          textlight: '#EAECF0',
          border: '#E4E7EC',
          success: '#12B76A',
          warning: '#F79009',
          error: '#F04438',
        },
      },
      fontFamily: {
        heading: ['"Plus Jakarta Sans"', 'sans-serif'],
        body: ['Inter', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 3px rgba(16, 24, 40, 0.06), 0 1px 2px rgba(16, 24, 40, 0.04)',
      },
    },
  },
  plugins: [],
}
