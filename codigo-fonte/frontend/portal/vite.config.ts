import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import tailwind from "tailwindcss";
import autoprefixer from "autoprefixer";
import theme from "../tailwind.config";
const root = fileURLToPath(new URL(".", import.meta.url));
export default defineConfig({
  root,
  base: "./",
  plugins: [react()],
  publicDir: false,
  css: {
    postcss: {
      plugins: [
        tailwind({
          ...theme,
          content: [
            root + "*.tsx",
            root + "../src/components/XuiStrongPasswordField.tsx",
            root + "../src/components/XuiCommercial*.tsx",
            root + "../src/main.css",
          ],
        }),
        autoprefixer(),
      ],
    },
  },
  server: { host: "127.0.0.1" },
  build: { outDir: "dist", emptyOutDir: true },
});
