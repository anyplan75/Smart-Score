// Copyright (c) 2026 anyplan75. All rights reserved.
// 악보 라이브러리와 음악 글꼴을 웹 화면이 읽을 수 있는 폴더로 복사합니다.
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(root, "node_modules/@coderline/alphatab");
const target = join(root, "public/alphatab");

rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
cpSync(join(source, "dist/alphaTab.min.js"), join(target, "alphaTab.min.js"));
cpSync(join(source, "dist/font"), join(target, "font"), { recursive: true });
cpSync(join(source, "LICENSE"), join(target, "LICENSE"));
