import { defineConfig } from "vite";

export default defineConfig({
  root: "ui",
  base: "./",
  build: { outDir: "../build/ui", emptyOutDir: true, sourcemap: false },
});
