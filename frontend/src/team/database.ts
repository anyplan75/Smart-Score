// Copyright (c) 2026 anyplan75. All rights reserved.

const NAME = "scoreforge-team";
const VERSION = 1;
export const STORES = ["session", "songs", "scores", "notes"] as const;
export type StoreName = (typeof STORES)[number];

let opening: Promise<IDBDatabase | null> | null = null;
/** 기기의 저장소를 쓸 수 없을 때 창을 닫기 전까지만 대신 담아 두는 곳 */
const memory = new Map<string, unknown>();

function open(): Promise<IDBDatabase | null> {
  opening ??= new Promise((resolve) => {
    try {
      const request = indexedDB.open(NAME, VERSION);
      request.onupgradeneeded = () => {
        for (const store of STORES) request.result.createObjectStore(store);
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
      request.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  return opening;
}

/** 이 기기에 저장할 수 있는지. 사생활 보호 창 같은 곳에서는 안 될 수 있습니다. */
export async function canStore(): Promise<boolean> {
  return (await open()) !== null;
}

function settle<Value>(request: IDBRequest<Value>): Promise<Value> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function read<Value>(store: StoreName, key: string): Promise<Value | undefined> {
  const database = await open();
  if (!database) return memory.get(`${store}/${key}`) as Value | undefined;
  return settle(database.transaction(store).objectStore(store).get(key));
}

export async function write(store: StoreName, key: string, value: unknown): Promise<void> {
  const database = await open();
  if (!database) {
    memory.set(`${store}/${key}`, value);
    return;
  }
  await settle(database.transaction(store, "readwrite").objectStore(store).put(value, key));
}

/** 고른 것만 남기고 지웁니다. 지난 합주의 악보가 계속 쌓이지 않게 합니다. */
export async function keepOnly(store: StoreName, wanted: (key: string) => boolean): Promise<void> {
  const database = await open();
  if (!database) return;
  const target = database.transaction(store, "readwrite").objectStore(store);
  for (const key of await settle(target.getAllKeys())) if (!wanted(String(key))) target.delete(key);
}
