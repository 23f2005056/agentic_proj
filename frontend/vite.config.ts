import basicSsl from "@vitejs/plugin-basic-ssl";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

const LOOPBACK = /^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(\/|$)/;

export default defineConfig(({ command, mode }) => {
  // The access code is sent to this address, and it is built into the files.
  const api = loadEnv(mode, ".", "VITE_").VITE_API_BASE_URL ?? "";
  if (command === "build" && /^http:/i.test(api) && !LOOPBACK.test(api)) {
    throw new Error("VITE_API_BASE_URL must start with https://");
  }
  return {
    // In development the site is served at https://localhost:5173 with a certificate made
    // on this computer, so the browser warns once. /api is forwarded to the local backend,
    // which listens on this computer only.
    plugins: [react(), ...(command === "serve" && mode !== "test" ? [basicSsl()] : [])],
    server: { port: 5173, strictPort: true, proxy: { "/api": "http://127.0.0.1:8000" } },
    test: { environment: "jsdom", setupFiles: "src/test/setup.ts", restoreMocks: true },
  };
});
