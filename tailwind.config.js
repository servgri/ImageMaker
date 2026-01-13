/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/templates/**/*.html", "./app/static/js/**/*.js"],
  theme: {
    extend: {
      colors: {
        base: "#000000",
        surface: "#0a0a0a",
        elevated: "#141414",
        muted: "#a3a3a3",
        subtle: "#262626",
        "neon-cyan": "#00f5ff",
        "neon-magenta": "#ff00aa",
        "neon-green": "#39ff14",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      boxShadow: {
        "neon-cyan": "0 0 8px #00f5ff40, 0 0 20px #00f5ff20",
        "neon-magenta": "0 0 8px #ff00aa40, 0 0 20px #ff00aa20",
        "neon-green": "0 0 8px #39ff1440, 0 0 20px #39ff1420",
      },
    },
  },
  plugins: [],
};
