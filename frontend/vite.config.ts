import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backendTarget = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/auth": { target: backendTarget, changeOrigin: false },
      "/appointments": { target: backendTarget, changeOrigin: false },
      "/conversations": { target: backendTarget, changeOrigin: false },
      "/handoffs": { target: backendTarget, changeOrigin: false },
      "/knowledge": { target: backendTarget, changeOrigin: false },
      "/metrics": { target: backendTarget, changeOrigin: false },
      "/providers": { target: backendTarget, changeOrigin: false },
      "/speech": { target: backendTarget, changeOrigin: false },
      "/health": { target: backendTarget, changeOrigin: false },
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});
