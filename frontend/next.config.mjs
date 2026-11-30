import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Use empty string for local dev (NEXT_PUBLIC_BASE_PATH=""), otherwise default to production path
const basePath = process.env.NEXT_PUBLIC_BASE_PATH !== undefined
  ? process.env.NEXT_PUBLIC_BASE_PATH
  : "/us/nj-ctc-increase";

const PUBLIC_URL = "https://www.policyengine.org/us/nj-ctc-increase";
const directVisit = [
  { type: "header", key: "x-forwarded-host", value: "nj-ctc-increase\\.vercel\\.app" },
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  ...(basePath ? { basePath } : {}),
  output: "standalone",
  // Set the output file tracing root to this project's frontend directory
  // to avoid issues with lockfiles in parent directories
  outputFileTracingRoot: path.join(__dirname),
  async redirects() {
    return [
      // Match the host root outside the app's base path.
      {
        source: "/",
        basePath: false,
        has: directVisit,
        destination: PUBLIC_URL,
        permanent: true,
      },
      // Match the bare base path before the wildcard to avoid a trailing-slash hop.
      {
        source: "/",
        has: directVisit,
        destination: PUBLIC_URL,
        permanent: true,
      },
      {
        source: "/:path*",
        has: directVisit,
        destination: `${PUBLIC_URL}/:path*`,
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
