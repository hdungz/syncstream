import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig, loadEnv } from "vite";
import type { Plugin } from "vite";
import react from "@vitejs/plugin-react";

// File wasm của IVS Player phục vụ ở /player/, không dùng /ivs/: đường /ivs/* trên CloudFront là bản ghi (S2.07).
function ivsAssets(): Plugin {
  const assets = [
    {
      source: "amazon-ivs-wasmworker.min.wasm",
      name: "amazonivsplayer.wasm",
      type: "application/wasm",
    },
    {
      source: "amazon-ivs-wasmworker.min.js",
      name: "amazon-ivs-wasmworker.min.js",
      type: "text/javascript",
    },
  ].map((asset) => ({
    ...asset,
    data: readFileSync(
      fileURLToPath(
        new URL(
          `./node_modules/amazon-ivs-player/dist/assets/${asset.source}`,
          import.meta.url,
        ),
      ),
    ),
  }));
  return {
    name: "syncstream-ivs-assets",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const asset = assets.find(
          (item) => req.url?.split("?")[0] === `/player/${item.name}`,
        );
        if (!asset) return next();
        res.setHeader("Content-Type", asset.type);
        res.end(asset.data);
      });
    },
    generateBundle() {
      for (const asset of assets)
        this.emitFile({
          type: "asset",
          fileName: `player/${asset.name}`,
          source: asset.data,
        });
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    plugins: [react(), ivsAssets()],
    resolve: { alias: { events: "events/" } },
    server: {
      proxy: {
        "/api": {
          target:
            env.VITE_DEV_API_PROXY || "https://dq0e5fo2btoub.cloudfront.net",
          changeOrigin: true,
          secure: true,
        },
      },
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (id.includes("amazon-ivs-player")) return "ivs-player";
            if (id.includes("amazon-ivs-chat-messaging")) return "ivs-chat";
            if (id.includes("aws-amplify") || id.includes("@aws-amplify"))
              return "auth";
          },
        },
      },
    },
  };
});
