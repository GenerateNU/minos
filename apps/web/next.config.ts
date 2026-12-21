import { cpSync } from "node:fs";
import type { NextConfig } from "next";

// Next serves these from the same origin in dev and production.
cpSync("node_modules/@excalidraw/excalidraw/dist/prod/fonts", "public/excalidraw/fonts", {
  recursive: true,
  force: false,
});

const nextConfig: NextConfig = {
  output: "standalone",
  // Agent instructions live in the root AGENTS.md, not a generated one here.
  agentRules: false,
  logging: { incomingRequests: false },
  async rewrites() {
    const api = process.env.API_URL ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: `${api}/:path*` }];
  },
  async headers() {
    return [
      { source: "/:path*", headers: [{ key: "Referrer-Policy", value: "no-referrer" }] },
      // Google sign-in and one-time recovery links render on the home page.
      { source: "/c/:path*", headers: [
        { key: "Cache-Control", value: "no-store" },
        { key: "Content-Security-Policy", value: "font-src 'self' data:; img-src 'self' blob: data:; connect-src 'self'" },
      ] },
      { source: "/", headers: [{ key: "Cache-Control", value: "no-store" }] },
    ];
  },
  devIndicators: false,
  // End-to-end runs use their own folder (see playwright.config.ts).
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  // The dev server is opened at 127.0.0.1 too (end-to-end tests, and machines
  // where localhost is slow), so let it load its own scripts there.
  allowedDevOrigins: ["127.0.0.1"],
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "**/@excalidraw/excalidraw/dist/**/*.js": {
        condition: { content: /ASSETS_FALLBACK_URL/ },
        loaders: ["./local-fonts.cjs"],
      },
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
