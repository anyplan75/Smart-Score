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

async function start() {
  const binary = backendBinary();
  const pages = webDir();
  if (!fs.existsSync(binary)) {
    dialog.showErrorBox("ScoreForge AI", "분석 서버 파일을 찾지 못했습니다. 앱을 다시 설치해 주세요.");
    app.quit();
    return;
  }
  if (!fs.existsSync(path.join(pages, "index.html"))) {
    dialog.showErrorBox("ScoreForge AI", "화면 파일을 찾지 못했습니다. 앱을 다시 설치해 주세요.");
    app.quit();
    return;
  }

  const port = await freePort("127.0.0.1");
  const stagePort = await freePort("0.0.0.0");
  const oscPort = await smartcuePort();
  const origin = `http://127.0.0.1:${port}`;
  const loading = new BrowserWindow({
    width: 520,
    height: 240,
    backgroundColor: "#0b0d10",
    autoHideMenuBar: true,
    webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
  });
  await loading.loadFile(path.join(__dirname, "loading.html"));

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
    dialog.showErrorBox("ScoreForge AI", `분석 서버가 꺼졌습니다. (${code ?? "알 수 없음"})`);
    app.quit();
  });

  try {
    await waitForServer(port);
  } catch {
    stopBackend();
    loading.close();
    dialog.showErrorBox("ScoreForge AI", "분석 서버를 켜지 못했습니다. 앱을 다시 열어 주세요.");
    app.quit();
    return;
  }

  const window = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1100,
    minHeight: 700,
    backgroundColor: "#0b0d10",
    autoHideMenuBar: true,
    webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
  });
  window.on("closed", () => {
    stopBackend();
  });
  await window.loadURL(origin);
  loading.close();
}

app.whenReady().then(start);

app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});

app.on("before-quit", () => {
  stopBackend();
});
