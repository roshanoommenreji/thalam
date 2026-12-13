/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The page is built to static files and served by the gateway (SPEC-005-R12). Node is a build
// tool only: nothing here runs in production. The dev proxy lets `vite` talk to `make web`.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", sourcemap: false },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/login": "http://127.0.0.1:8000",
      "/auth": "http://127.0.0.1:8000",
      "/logout": "http://127.0.0.1:8000",
    },
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/setup.ts"] },
});
