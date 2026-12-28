// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Metadata, Viewport } from "next";
import { TeamApp } from "@/components/team/team-app";

export const metadata: Metadata = {
  title: "ScoreForge AI 합주",
  description: "합주 악보",
  manifest: "/team.webmanifest",
  appleWebApp: { capable: true, title: "합주 악보", statusBarStyle: "black" },
  referrer: "no-referrer",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  // 필기하거나 버튼을 빠르게 누를 때 화면이 확대되지 않게 합니다. 악보는 따로 키울 수 있습니다.
  maximumScale: 1,
  viewportFit: "cover",
  colorScheme: "dark",
  themeColor: "#0b0d10",
};

export default function TeamPage() {
  return <TeamApp />;
}
