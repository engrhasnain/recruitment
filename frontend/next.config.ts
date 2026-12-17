import type { NextConfig } from "next";

const api = process.env.AGENCY_API_URL ?? "http://127.0.0.1:8100";

const nextConfig: NextConfig = {
  // The browser only talks to this server; API calls are passed on, so there is one address to share.
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
};

export default nextConfig;
