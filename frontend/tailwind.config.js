/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        brand: { 50: "#eef4ff", 100: "#dbe6fe", 200: "#bfd3fe", 300: "#93b4fd", 400: "#608bfa", 500: "#3b65f5", 600: "#2547ea", 700: "#1d36d7", 800: "#1e2fae", 900: "#1e2e89", 950: "#161d53" },
        accent: { 400: "#2dd4bf", 500: "#14b8a6", 600: "#0d9488" },
      },
      fontFamily: { sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "Roboto", "sans-serif"] },
    },
  },
  plugins: [],
};
