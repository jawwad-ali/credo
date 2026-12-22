import type { NextConfig } from "next";

// Sent with every response. There is no Content-Security-Policy for scripts yet: Stripe's card form
// needs its own allowances and a nonce makes every page render per request. HSTS is set where
// HTTPS ends (CloudFront), not here.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  // The container image ships only the files the server needs. `next start` on a laptop wants
  // the normal build, so the Dockerfile asks for this.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // No page resizes images, so the image library stays out of the container.
  images: { unoptimized: true },
  outputFileTracingExcludes: { "*": ["node_modules/sharp/**", "node_modules/@img/**"] },
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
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
