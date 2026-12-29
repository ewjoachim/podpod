import { SvelteMap } from 'svelte/reactivity';
import type { StackItem } from './api';

const AHEAD_S = 2 * 3600;

/** Episodes on this device, as blob: URLs: the player needs them without waiting. */
export const downloads = new SvelteMap<string, string>();

// Only the installed app: a browser tab on a computer has little use for 2 h of audio.
const enabled = matchMedia('(display-mode: standalone)').matches;

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('podpod', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('audio');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function withStore<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction('audio', mode);
      const request = run(tx.objectStore('audio'));
      tx.oncomplete = () => resolve(request.result);
      tx.onerror = tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

/** Makes the episodes saved earlier playable. Call once, before anything plays. */
export async function openDownloads(): Promise<void> {
  if (!enabled) return;
  void navigator.storage?.persist?.();
  for (const id of (await withStore('readonly', (s) => s.getAllKeys())) as string[]) {
    downloads.set(id, URL.createObjectURL(await withStore('readonly', (s) => s.get(id) as IDBRequest<Blob>)));
  }
}

async function remove(id: string): Promise<void> {
  URL.revokeObjectURL(downloads.get(id)!);
  downloads.delete(id);
  await withStore('readwrite', (s) => s.delete(id));
}

/** The next 2 h of listening; the episode that crosses the limit is included. */
function wanted(items: StackItem[]): string[] {
  let budget = AHEAD_S;
  const ids: string[] = [];
  for (const item of items) {
    if (budget <= 0) break;
    ids.push(item.episode_id);
    budget -= Math.max(0, (item.duration_s ?? 3600) - item.position_s);
  }
  return ids;
}

let syncing = false;

/** Brings what's on the device in line with the stack. `playing` is never removed. */
export async function syncDownloads(items: StackItem[], playing: string | undefined): Promise<void> {
  if (!enabled || syncing || !navigator.onLine) return;
  syncing = true;
  try {
    const ids = wanted(items);
    for (const id of downloads.keys()) if (id !== playing && !ids.includes(id)) await remove(id);
    for (const id of ids) {
      if (downloads.has(id)) continue;
      const response = await fetch(`/api/episodes/${id}/audio`);
      if (!response.ok) continue;
      const blob = await response.blob();
      await withStore('readwrite', (s) => s.put(blob, id));
      downloads.set(id, URL.createObjectURL(blob));
    }
  } catch {
    // Offline or out of space: the next sync tries again.
  } finally {
    syncing = false;
  }
}

export async function clearDownloads(): Promise<void> {
  for (const id of [...downloads.keys()]) await remove(id);
}
