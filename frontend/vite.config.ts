import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development, /api is forwarded to the local backend.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy: { "/api": "http://127.0.0.1:8000" } },
  test: { environment: "jsdom", setupFiles: "src/test/setup.ts", restoreMocks: true },
});
