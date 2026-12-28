import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  // 배포 빌드에서 내부 구조가 드러나지 않게 합니다.
  productionBrowserSourceMaps: false,
  compiler: { removeConsole: process.env.NODE_ENV === "production" },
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
