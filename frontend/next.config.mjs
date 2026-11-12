/**
 * Static export (ADR-013): `npm run build` writes plain files to out/, which
 * `verikg serve` mounts at "/". No Node server runs in production, so every
 * route is a static page that reads its id from the query string.
 * @type {import('next').NextConfig}
 */
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const nextConfig = {
  output: "export",
  // A stray package-lock.json in the home folder makes Next infer the wrong
  // workspace root and skip generating .next/types. Pin it to this folder.
  outputFileTracingRoot: dirname(fileURLToPath(import.meta.url)),
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
