import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

const here = path.dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  // Static export outputs to web/out for static hosting.
  output: "export",
  images: {
    unoptimized: true,
  },
  // The site reads ../data/verified at build time, so trace from the repo root.
  outputFileTracingRoot: path.join(here, ".."),
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
