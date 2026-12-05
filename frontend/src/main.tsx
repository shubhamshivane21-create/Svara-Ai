import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { initTheme } from "./components/ThemeSwitcher";
import "./styles.css";

if (
  typeof window !== "undefined" &&
  (window.location.hostname === "127.0.0.1" || window.location.hostname === "::1" || window.location.hostname === "[::1]")
) {
  const canonicalUrl = new URL(window.location.href);
  canonicalUrl.hostname = "localhost";
  window.location.replace(canonicalUrl.toString());
}

initTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
