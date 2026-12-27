import type { NextConfig } from "next";

const apiUrl = process.env.INTERNAL_API_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  // In production the reverse proxy sends /api to the API server. This is for development.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default config;
