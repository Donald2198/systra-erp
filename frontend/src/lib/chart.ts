// Paleta categórica validada (orden fijo) y tintas para gráficos en modo claro/oscuro.
export const isDark = () => document.documentElement.classList.contains("dark");
export const series = () => (isDark() ? ["#338ced", "#e76624", "#00a888", "#d28e05"] : ["#257de0", "#f47230", "#00b894", "#f2a600"]);
export const ink = () => (isDark() ? { text: "#9c9c9c", grid: "#2a2f3a", surface: "#0f172a" } : { text: "#666666", grid: "#e5e7eb", surface: "#ffffff" });
