import { useEffect, useState } from "react";

export type SvaraTheme = "forest" | "navy" | "light";

const THEMES: { id: SvaraTheme; label: string; swatch: string }[] = [
  { id: "forest", label: "Forest", swatch: "#285947" },
  { id: "navy", label: "Midnight", swatch: "#364fc7" },
  { id: "light", label: "Paper", swatch: "#e8e3d5" },
];

export function initTheme(): SvaraTheme {
  const saved = typeof window !== "undefined" ? localStorage.getItem("svara-theme") : null;
  const version = typeof window !== "undefined" ? localStorage.getItem("svara-theme-version") : null;
  // Reset the prior Paper default once, while preserving choices made after
  // Forest became the product default.
  const theme: SvaraTheme = version === "3" && (saved === "forest" || saved === "navy" || saved === "light") ? saved : "forest";
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("data-theme", theme);
  }
  return theme;
}

export default function ThemeSwitcher({ compact = false }: { compact?: boolean }) {
  const [theme, setTheme] = useState<SvaraTheme>(() => initTheme());

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("svara-theme", theme);
    localStorage.setItem("svara-theme-version", "3");
  }, [theme]);

  return (
    <div className={"theme-switcher" + (compact ? " theme-switcher-compact" : "")} role="group" aria-label="Color theme">
      {!compact && <span className="theme-switcher-label">Theme</span>}
      <div className="theme-pills">
        {THEMES.map((item) => (
          <button
            key={item.id}
            type="button"
            className={"theme-pill" + (theme === item.id ? " active" : "")}
            onClick={() => setTheme(item.id)}
            aria-pressed={theme === item.id}
            title={`Switch to ${item.label} theme`}
          >
            <i style={{ background: item.swatch }} aria-hidden="true" />
            {!compact && <span>{item.label}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}
