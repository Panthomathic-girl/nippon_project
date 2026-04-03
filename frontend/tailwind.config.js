/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#E8EEF9",
        mist: "#94A3B8",
        line: "rgba(122, 160, 221, 0.12)",
        surface: "#151E2D",
        panel: "#1A2434",
        panel2: "#202B3C",
        accent: "#5AA6FF",
        mint: "#57D0B1",
        amber: "#FFB347",
      },
      boxShadow: {
        panel: "0 20px 40px rgba(2, 6, 23, 0.32)",
      },
      backgroundImage: {
        grid: "linear-gradient(rgba(98,121,170,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(98,121,170,0.08) 1px, transparent 1px)"
      }
    },
  },
  plugins: [],
};
