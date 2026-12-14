import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev`: panel na http://localhost:5173, API z backendu uruchomionego lokalnie (uvicorn :8000)
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: "http://localhost:8000", ws: true },
    },
  },
});
