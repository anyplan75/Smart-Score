// Copyright (c) 2026 anyplan75. All rights reserved.
import type * as AlphaTab from "@coderline/alphatab";

export type AlphaTabModule = typeof AlphaTab;

const SCRIPT = "/alphatab/alphaTab.min.js";
export const FONT_DIRECTORY = "/alphatab/font/";

let loading: Promise<AlphaTabModule> | null = null;

/**
 * 악보 라이브러리를 필요할 때 한 번만 불러옵니다.
 * 묶음 파일에 넣지 않고 그대로 불러와야 라이브러리가 자기 주소를 알고 작업용 스레드를 띄울 수 있습니다.
 */
export function loadAlphaTab(): Promise<AlphaTabModule> {
  loading ??= new Promise<AlphaTabModule>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.onload = () => {
      const { alphaTab } = window as unknown as { alphaTab?: AlphaTabModule };
      if (alphaTab) resolve(alphaTab);
      else reject(new Error("악보 라이브러리를 찾지 못했습니다."));
    };
    script.onerror = () => {
      script.remove();
      loading = null;
      reject(new Error("악보 라이브러리를 불러오지 못했습니다."));
    };
    document.head.append(script);
  });
  return loading;
}
