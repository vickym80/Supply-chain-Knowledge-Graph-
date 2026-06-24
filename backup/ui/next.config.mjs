const FASTAPI_URL = process.env.FASTAPI_URL ?? "http://localhost:9050";

/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${FASTAPI_URL}/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
