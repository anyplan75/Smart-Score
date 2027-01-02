// Copyright (c) 2026 anyplan75. All rights reserved.
// 앱 창을 열 때 분석 서버를 켜고, 창을 닫으면 서버도 끝냅니다.

const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("child_process");
const dgram = require("dgram");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

let backend = null;
let stopping = false;
let showingFailure = false;
let failureTitleText = "";
// 첫 화면이 이 시간 안에 안 붙으면 실패로 봅니다.
const PAGE_LOAD_MS = 8000;
const PAGE_PROBE_MS = 2000;
const FAIL_LOAD_MS = 2000;

function resourcesDir() {
  if (app.isPackaged) return process.resourcesPath;
  return path.join(__dirname, "..", "release");
}

function backendBinary() {
  const folder = app.isPackaged
    ? path.join(process.resourcesPath, "backend")
    : path.join(__dirname, "..", "release", "backend", "scoreforge-backend");
  const name = process.platform === "win32" ? "scoreforge-backend.exe" : "scoreforge-backend";
  return path.join(folder, name);
}

function webDir() {
  if (app.isPackaged) return path.join(process.resourcesPath, "web");
  return path.join(__dirname, "..", "frontend", "out");
}

function freePort(host) {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, host, () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function udpFree(port) {
  return new Promise((resolve) => {
    const socket = dgram.createSocket("udp4");
    socket.once("error", () => {
      socket.close();
      resolve(false);
    });
    socket.bind(port, "127.0.0.1", () => {
      socket.close(() => resolve(true));
    });
  });
}

function freeUdpPort() {
  return new Promise((resolve, reject) => {
    const socket = dgram.createSocket("udp4");
    socket.once("error", reject);
    socket.bind(0, "127.0.0.1", () => {
      const address = socket.address();
      const port = typeof address === "object" && address ? address.port : 0;
      socket.close(() => resolve(port));
    });
  });
}

async function smartcuePort() {
  if (await udpFree(9000)) return 9000;
  return freeUdpPort();
}

function waitForServer(port) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      const request = http.get({ host: "127.0.0.1", port, path: "/api/runtime", timeout: 1000 }, (response) => {
        response.resume();
        if (response.statusCode === 200) resolve();
        else retry();
      });
      request.on("error", retry);
      request.on("timeout", () => {
        request.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() - started > 120000) {
        reject(new Error("서버가 준비되지 않았습니다."));
        return;
      }
      setTimeout(tick, 300);
    };
    tick();
  });
}

function stopBackend() {
  if (!backend || backend.killed) return;
  stopping = true;
  const pid = backend.pid;
  try {
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(pid), "/t", "/f"]);
    } else {
      process.kill(-pid, "SIGTERM");
    }
  } catch {
    try {
      backend.kill("SIGTERM");
    } catch {
      // 이미 끝난 프로세스입니다.
    }
  }
  backend = null;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function windowTitle(window) {
  if (!window || window.isDestroyed()) return "";
  const fromPage = window.webContents.getTitle() || "";
  const fromWindow = window.getTitle() || "";
  return fromPage || fromWindow;
}

function pageAttached(window) {
  if (!window || window.isDestroyed()) return false;
  const url = window.webContents.getURL() || "";
  const title = windowTitle(window);
  // 빈 문서, 기본 제목, 주소만 남은 제목은 첫 화면이 붙은 것으로 보지 않습니다.
  return url.startsWith("http://127.0.0.1") && title.includes("ScoreForge AI");
}

function probeMainPage(origin, timeoutMs) {
  return new Promise((resolve) => {
    let parsed;
    try {
      parsed = new URL(origin);
    } catch {
      resolve({ stage: "연결", detail: "주소가 올바르지 않습니다." });
      return;
    }
    const host = parsed.hostname;
    const port = Number(parsed.port);
    const socket = net.connect({ host, port });
    let settled = false;
    let connected = false;
    let buf = "";
    const finish = (result) => {
      if (settled) return;
      settled = true;
      try {
        socket.destroy();
      } catch {
        // 이미 닫힌 연결입니다.
      }
      resolve(result);
    };
    socket.setTimeout(timeoutMs);
    socket.on("connect", () => {
      connected = true;
      socket.write(`GET / HTTP/1.1\r\nHost: ${host}\r\nConnection: close\r\n\r\n`);
    });
    socket.on("data", (chunk) => {
      buf += chunk.toString("utf8");
    });
    socket.on("timeout", () => {
      if (!connected) finish({ stage: "연결", detail: "시간 안에 연결되지 않았습니다." });
      else if (!buf) finish({ stage: "서버 응답", detail: "시간 안에 답이 없습니다." });
      else finish({ stage: "서버 응답", detail: "답이 끝나지 않았습니다." });
    });
    socket.on("error", (error) => {
      finish({ stage: "연결", detail: error.code || "연결하지 못했습니다." });
    });
    socket.on("end", () => {
      const status = /^HTTP\/1\.[01] (\d+)/.exec(buf);
      const code = status ? status[1] : "";
      if (code === "200" && buf.includes("ScoreForge AI")) {
        finish({ stage: "문서 없음", detail: "서버는 첫 화면을 보냈습니다." });
      } else if (buf) {
        finish({ stage: "서버 응답", detail: code ? `상태 ${code}` : "첫 화면이 아닙니다." });
      } else {
        finish({ stage: connected ? "서버 응답" : "연결", detail: "빈 답입니다." });
      }
    });
  });
}

function probeMainPageLimited(origin, timeoutMs) {
  // 단계 확인이 멈춰도 실패 화면은 나와야 합니다.
  return Promise.race([
    probeMainPage(origin, timeoutMs),
    sleep(timeoutMs + 300).then(() => ({
      stage: "확인 안 됨",
      detail: "단계 확인이 끝나지 않았습니다.",
    })),
  ]);
}

function stallMessage(probe, extra) {
  const heads = {
    연결: "첫 화면에 연결하지 못했습니다.",
    "서버 응답": "분석 서버가 첫 화면을 보내지 않았습니다.",
    "문서 없음": "첫 화면 문서가 창에 붙지 않았습니다.",
    "확인 안 됨": "첫 화면 문서가 창에 붙지 않았습니다.",
  };
  const head = heads[probe.stage] || "첫 화면을 열지 못했습니다.";
  const bits = [`멈춘 단계: ${probe.stage}`];
  if (probe.detail) bits.push(probe.detail);
  if (extra) bits.push(extra);
  return `${head} (${bits.join(", ")})`;
}

function failureTitle(message) {
  const match = /멈춘 단계:\s*([^,)]+)/.exec(message || "");
  if (match) return `멈춘 단계: ${match[1].trim()}`;
  return message || "첫 화면을 열지 못했습니다.";
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function failPageHtml(text) {
  const title = escapeHtml(failureTitle(text));
  const body = escapeHtml(text);
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${title}</title>
<style>html,body{margin:0;height:100%;background:#0b0d10;color:#e8edf2;font-family:sans-serif}
main{min-height:100%;display:flex;align-items:center;justify-content:center;padding:32px;box-sizing:border-box}
p{margin:0;max-width:720px;font-size:22px;line-height:1.5;text-align:center}</style></head>
<body><main><p>${body}</p></main></body></html>`;
}

function withTimeout(promise, ms) {
  return Promise.race([
    promise,
    sleep(ms).then(() => {
      throw new Error("시간 초과");
    }),
  ]);
}

async function describeStall(window, origin, error, aborted) {
  try {
    if (!showingFailure && window && !window.isDestroyed()) window.webContents.stop();
  } catch {
    // 이미 멈춘 화면입니다.
  }
  const probe = await probeMainPageLimited(origin, PAGE_PROBE_MS);
  const extra = [];
  if (error && error.code === "LOAD_TIMEOUT") extra.push(`제한 시간 ${PAGE_LOAD_MS / 1000}초`);
  if (aborted) extra.push(`화면 열기 취소 ${aborted}번`);
  if (
    error &&
    error.code &&
    error.code !== "LOAD_TIMEOUT" &&
    error.code !== "LOAD_ABORTED" &&
    error.code !== "NO_DOCUMENT"
  ) {
    extra.push(String(error.code));
  }
  return stallMessage(probe, extra.join(", "));
}

async function loadMainPage(window, origin) {
  let aborted = 0;
  let loadError = null;
  const onFail = (_event, code, _description, _url, isMainFrame) => {
    if (!isMainFrame || showingFailure) return;
    if (code === -3) aborted += 1;
    else loadError = { code: String(code), message: _description };
  };
  window.webContents.on("did-fail-load", onFail);

  window.loadURL(origin).catch((error) => {
    if (showingFailure) return;
    const code = error && error.code ? String(error.code) : "";
    if (code === "ERR_ABORTED" || code === "-3") {
      aborted += 1;
      return;
    }
    loadError = error;
  });

  const started = Date.now();
  try {
    while (Date.now() - started < PAGE_LOAD_MS) {
      if (showingFailure || window.isDestroyed()) return;
      if (pageAttached(window)) return;
      if (loadError) {
        const error = new Error(loadError.message || "첫 화면을 열지 못했습니다.");
        error.code = loadError.code || "LOAD_FAILED";
        throw error;
      }
      if (aborted >= 2 && !window.webContents.isLoadingMainFrame()) {
        const error = new Error("화면 열기가 취소되었습니다.");
        error.code = "LOAD_ABORTED";
        throw error;
      }
      await sleep(100);
    }
    if (pageAttached(window)) return;
    const error = new Error("문서 없음");
    error.code = "LOAD_TIMEOUT";
    throw error;
  } catch (error) {
    const message = await describeStall(window, origin, error, aborted);
    throw new Error(message);
  } finally {
    if (!window.isDestroyed()) {
      window.webContents.removeListener("did-fail-load", onFail);
    }
  }
}

function watchMainPage(window, origin, loading) {
  // 열기 함수가 성공으로 끝나도, 8초 뒤 문서가 없으면 실패 화면을 붙입니다.
  setTimeout(async () => {
    if (showingFailure || !window || window.isDestroyed() || pageAttached(window)) return;
    const message = await describeStall(
      window,
      origin,
      { code: "LOAD_TIMEOUT" },
      0,
    );
    if (showingFailure || window.isDestroyed() || pageAttached(window)) return;
    await showFailure(window, message);
    if (loading && !loading.isDestroyed()) loading.close();
  }, PAGE_LOAD_MS);
}

function rendererGoneText(details) {
  const reason = details && details.reason ? details.reason : "";
  const names = {
    crashed: "화면이 꺼졌습니다.",
    killed: "화면이 종료되었습니다.",
    oom: "화면이 메모리 부족으로 꺼졌습니다.",
    "launch-failed": "화면을 시작하지 못했습니다.",
    "integrity-failure": "화면 파일이 올바르지 않습니다.",
  };
  return names[reason] || "화면 프로세스가 종료되었습니다.";
}

function openWindow(options) {
  const window = new BrowserWindow({
    backgroundColor: "#0b0d10",
    autoHideMenuBar: true,
    webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
    ...options,
  });
  window.webContents.on("page-title-updated", (event) => {
    if (!showingFailure) return;
    event.preventDefault();
    if (failureTitleText) window.setTitle(failureTitleText);
  });
  window.webContents.on("render-process-gone", (_event, details) => {
    showFailure(window, rendererGoneText(details));
  });
  window.webContents.on("did-fail-load", (_event, code, description, _url, isMainFrame) => {
    // 화면을 바꾸는 중의 취소는 실패로 보지 않습니다.
    if (!isMainFrame || code === -3 || showingFailure) return;
    // 첫 화면이 붙기 전의 실패는 멈춘 단계를 붙여 따로 보여 줍니다.
    if (!pageAttached(window)) return;
    showFailure(window, `첫 화면을 열지 못했습니다. (${description || code})`);
  });
  return window;
}

async function showFailure(window, message) {
  if (showingFailure) return;
  showingFailure = true;
  stopBackend();
  const text = message || "첫 화면을 열지 못했습니다.";
  const title = failureTitle(text);
  failureTitleText = title;
  if (!window || window.isDestroyed()) {
    dialog.showErrorBox(title, text);
    return;
  }
  window.setTitle(title);
  const failFile = path.join(__dirname, "fail.html");
  try {
    await withTimeout(window.loadFile(failFile, { query: { reason: text } }), FAIL_LOAD_MS);
  } catch {
    try {
      const dataUrl = `data:text/html;charset=utf-8,${encodeURIComponent(failPageHtml(text))}`;
      await withTimeout(window.loadURL(dataUrl), FAIL_LOAD_MS);
    } catch {
      dialog.showErrorBox(title, text);
    }
  }
  if (!window.isDestroyed()) window.setTitle(title);
}

async function start() {
  const binary = backendBinary();
  const pages = webDir();
  const loading = openWindow({
    width: 520,
    height: 240,
  });

  if (!fs.existsSync(binary)) {
    await showFailure(loading, "분석 서버 파일을 찾지 못했습니다. 앱을 다시 설치해 주세요.");
    return;
  }
  if (!fs.existsSync(path.join(pages, "index.html"))) {
    await showFailure(loading, "화면 파일을 찾지 못했습니다. 앱을 다시 설치해 주세요.");
    return;
  }

  try {
    await loading.loadFile(path.join(__dirname, "loading.html"));
  } catch (error) {
    const detail = error && error.code ? error.code : "준비 화면";
    await showFailure(loading, `준비 화면을 열지 못했습니다. (${detail})`);
    return;
  }

  const port = await freePort("127.0.0.1");
  const stagePort = await freePort("0.0.0.0");
  const oscPort = await smartcuePort();
  const origin = `http://127.0.0.1:${port}`;

  const logDir = app.getPath("userData");
  fs.mkdirSync(logDir, { recursive: true });
  const log = fs.openSync(path.join(logDir, "server.log"), "a");
  // 샌드박스 안에서도 쓸 수 있게 곡과 모델은 앱 사용자 폴더에 둡니다.
  const dataDir = path.join(logDir, "data");
  const modelDir = path.join(logDir, "models");
  const secretDir = path.join(logDir, "비밀파일");
  fs.mkdirSync(dataDir, { recursive: true });
  fs.mkdirSync(modelDir, { recursive: true });

  backend = spawn(binary, [], {
    detached: process.platform !== "win32",
    stdio: ["ignore", log, log],
    env: {
      ...process.env,
      SCOREFORGE_HOST: "127.0.0.1",
      SCOREFORGE_PORT: String(port),
      SCOREFORGE_STAGE_PORT: String(stagePort),
      SCOREFORGE_ALLOWED_ORIGINS: `${origin},http://localhost:${port}`,
      SCOREFORGE_WEB_URL: origin,
      SCOREFORGE_WEB_DIR: pages,
      SCOREFORGE_SMARTCUE_OSC_PORT: String(oscPort),
      SCOREFORGE_DATA_DIR: dataDir,
      SCOREFORGE_MODEL_DIR: modelDir,
      SCOREFORGE_SECRET_DIR: secretDir,
    },
  });
  backend.on("exit", (code) => {
    if (stopping) return;
    const window = BrowserWindow.getAllWindows().find((item) => !item.isDestroyed()) || loading;
    showFailure(window, `분석 서버가 꺼졌습니다. (${code ?? "알 수 없음"})`);
  });

  try {
    await waitForServer(port);
  } catch {
    await showFailure(loading, "분석 서버를 켜지 못했습니다. 앱을 다시 열어 주세요.");
    return;
  }

  const window = openWindow({
    width: 1440,
    height: 920,
    minWidth: 1100,
    minHeight: 700,
  });
  window.on("closed", () => {
    stopBackend();
  });
  watchMainPage(window, origin, loading);
  try {
    await loadMainPage(window, origin);
  } catch (error) {
    const detail = error && error.message ? error.message : "첫 화면을 열지 못했습니다.";
    await showFailure(window, detail);
    if (!loading.isDestroyed()) loading.close();
    return;
  }
  if (showingFailure) {
    if (!loading.isDestroyed()) loading.close();
    return;
  }
  if (!pageAttached(window)) {
    const detail = await describeStall(window, origin, { code: "NO_DOCUMENT" }, 0);
    await showFailure(window, detail);
    if (!loading.isDestroyed()) loading.close();
    return;
  }
  if (!loading.isDestroyed()) loading.close();
}

app.whenReady().then(() =>
  start().catch(async (error) => {
    const detail = error && error.message ? error.message : "알 수 없음";
    const window = BrowserWindow.getAllWindows().find((item) => !item.isDestroyed());
    await showFailure(window, `앱을 준비하지 못했습니다. (${detail})`);
  }),
);

app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});

app.on("before-quit", () => {
  stopBackend();
});
