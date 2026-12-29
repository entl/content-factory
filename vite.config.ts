import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { apiProxy, ownOriginOnly } from "./web/dev/devServer.ts";

const folder = (path: string) => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
  root: folder("./web"),
  // The repository's `.env` holds secrets the pages must never see.
  envDir: false,
  plugins: [react(), tailwindcss(), ownOriginOnly()],
  resolve: { alias: { "@": folder("./web/src") } },
  // The Content-Security-Policy refuses files inlined as `data:` addresses.
  build: { outDir: "dist", emptyOutDir: true, assetsInlineLimit: 0 },
  server: {
    host: "127.0.0.1",
    strictPort: true,
    cors: false,
    fs: { allow: [folder("./web"), folder("./node_modules")] },
    proxy: apiProxy(process.env.API_PORT ?? "8765"),
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "dev/**/*.test.ts", "test/**/*.test.{ts,tsx}"],
    setupFiles: ["test/setup.ts"],
  },
});
