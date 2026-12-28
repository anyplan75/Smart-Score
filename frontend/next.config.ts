import type { NextConfig } from "next";

const packaged = process.env.SCOREFORGE_STATIC === "1";

const nextConfig: NextConfig = {
  // 설치 파일은 화면을 파일로만 내보내고, 서버는 파이썬이 맡습니다.
  ...(packaged
    ? { output: "export" as const, trailingSlash: true, images: { unoptimized: true } }
    : { cacheComponents: true, partialPrefetching: true }),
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
