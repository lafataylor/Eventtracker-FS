/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: false,
  eslint: {
    ignoreDuringBuilds: true,
  },
  trailingSlash: true,
  async redirects() {
    // Root "/" and "/es" redirect in middleware so lastCity can win over a
    // hardcoded Mexico City start (LAF-184). Dashless city URLs — same rule
    // as FE/utils/locationSlug.ts.
    return [];
  },
};

module.exports = nextConfig;
