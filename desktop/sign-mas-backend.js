// Mac App Store 묶음 안의 분석 서버를 같은 팀 인증서로 서명합니다.
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const IDENTITY = "3rd Party Mac Developer Application: JUN CHO (ZJYZ656BL8)";

function isMachO(filePath) {
  try {
    const output = execFileSync("file", ["-b", filePath], { encoding: "utf8" });
    return output.includes("Mach-O");
  } catch {
    return false;
  }
}

function walk(dir, found) {
  for (const name of fs.readdirSync(dir)) {
    const full = path.join(dir, name);
    const stat = fs.lstatSync(full);
    if (stat.isSymbolicLink()) continue;
    if (stat.isDirectory()) walk(full, found);
    else if (stat.isFile() && isMachO(full)) found.push(full);
  }
}

exports.default = async function signMasBackend(context) {
  if (context.electronPlatformName !== "mas") return;
  const backendDir = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`, "Contents", "Resources", "backend");
  if (!fs.existsSync(backendDir)) {
    throw new Error("Mac App Store 묶음에 분석 서버가 없습니다.");
  }
  const entitlements = path.join(__dirname, "entitlements", "mas.inherit.plist");
  const binaries = [];
  walk(backendDir, binaries);
  binaries.sort((a, b) => b.length - a.length);
  for (const binary of binaries) {
    execFileSync("codesign", [
      "--force",
      "--timestamp",
      "--options",
      "runtime",
      "--entitlements",
      entitlements,
      "--sign",
      IDENTITY,
      binary,
    ]);
  }
  console.log(`분석 서버 서명 파일 수: ${binaries.length}`);
};
