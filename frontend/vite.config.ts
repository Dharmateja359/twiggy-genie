import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev server proxies the API + MCP to the FastAPI process. No secrets are read here: only VITE_API_ORIGIN (a public URL).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000", "/mcp": "http://127.0.0.1:8000" } },
  build: { outDir: "dist", sourcemap: false },
});
