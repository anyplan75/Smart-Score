// Copyright (c) 2026 anyplan75. All rights reserved.
// 팀원 화면을 이 기기에 저장해, 연결이 끊긴 채로 새로고침해도 열리게 합니다. HTTPS에서만 동작합니다.
// 곡과 악보는 화면이 IndexedDB에 따로 저장하므로 여기서는 화면 파일만 다룹니다.
const CACHE = "scoreforge-team-1";
const PAGE = "/team";
const WAIT_MS = 1500;

const isPage = (url) => url.pathname === PAGE;
/** 내용이 바뀌면 이름도 바뀌는 파일 */
const isBundle = (url) => url.pathname.startsWith("/_next/static/");
const isAsset = (url) =>
  isBundle(url) ||
  url.pathname.startsWith("/alphatab/") ||
  ["/icon.svg", "/team.webmanifest"].includes(url.pathname);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(PAGE))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

// 이 파일이 켜지기 전에 화면이 이미 받은 파일을 알려 주면 그것도 저장합니다.
// 새 버전의 화면이 쓰지 않는 옛 묶음 파일은 이때 지웁니다.
self.addEventListener("message", (event) => {
  const wanted = event.data.filter((address) => isAsset(new URL(address)));
  event.waitUntil(
    caches.open(CACHE).then(async (cache) => {
      const saved = await cache.keys();
      const old = saved.filter(({ url }) => isBundle(new URL(url)) && !wanted.includes(url));
      await Promise.all(old.map((request) => cache.delete(request)));
      await Promise.all(
        wanted.map(async (address) => {
          if (!(await cache.match(address))) await cache.add(address);
        }),
      );
    }),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (isPage(url)) event.respondWith(page(event.request));
  else if (isAsset(url)) event.respondWith(asset(event.request));
});

async function page(request) {
  const cache = await caches.open(CACHE);
  const saved = await cache.match(PAGE);
  const fresh = fetch(request).then((response) => {
    if (response.ok) void cache.put(PAGE, response.clone());
    return response;
  });
  if (!saved) return fresh;
  // Wi-Fi가 끊기면 실패를 알기까지 오래 걸릴 수 있어 잠깐만 기다립니다.
  const late = new Promise((resolve) => setTimeout(() => resolve(saved), WAIT_MS));
  return Promise.race([fresh.then((response) => (response.ok ? response : saved)), late]).catch(() => saved);
}

async function asset(request) {
  const cache = await caches.open(CACHE);
  const saved = await cache.match(request.url);
  const download = async () => {
    const response = await fetch(request);
    if (response.ok) void cache.put(request.url, response.clone());
    return response;
  };
  if (!saved) return download();
  // 이름이 그대로인 채 내용이 바뀔 수 있는 파일은 다음에 열 때를 위해 뒤에서 새로 받아 둡니다.
  if (!isBundle(new URL(request.url))) void download().catch(() => {});
  return saved;
}
