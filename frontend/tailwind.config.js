/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
      },
      colors: {
        ink: "#E8EEF9",
        mist: "#8B9BB5",
        line: "rgba(100, 140, 200, 0.10)",
        surface: "#0B1120",
        panel: "#111827",
        panel2: "#1A2332",
        accent: "#6C8EFF",
        mint: "#34D399",
        amber: "#FBBF24",
        danger: "#F87171",
      },
      boxShadow: {
        panel: "0 8px 32px rgba(0, 0, 0, 0.24)",
        glow: "0 0 20px rgba(108, 142, 255, 0.15)",
        "glow-mint": "0 0 20px rgba(52, 211, 153, 0.12)",
        card: "0 4px 24px rgba(0, 0, 0, 0.18)",
      },
      borderRadius: {
        "2xl": "16px",
        "3xl": "20px",
        "4xl": "24px",
      },
      animation: {
        "pulse-slow": "pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        "fade-in": "fadeIn 0.3s ease-out",
        "slide-up": "slideUp 0.3s ease-out",
        "slide-in-right": "slideInRight 0.3s ease-out",
      },
      keyframes: {
        fadeIn: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        slideUp: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        slideInRight: {
          "0%": { opacity: "0", transform: "translateX(16px)" },
          "100%": { opacity: "1", transform: "translateX(0)" },
        },
      },
    },
  },
  plugins: [],
};
