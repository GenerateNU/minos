import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Agent instructions live in the root AGENTS.md, not a generated one here.
  agentRules: false,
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
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
