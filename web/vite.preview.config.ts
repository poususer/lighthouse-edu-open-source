import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5175,
    strictPort: true,
    proxy: { "/api": "http://localhost:8000" },
    fs: {
      allow: [
        process.cwd(),
        "C:/agent_project/lighthouse-edu-workspace/lighthouse-edu/web/node_modules",
      ],
    },
  },
});
