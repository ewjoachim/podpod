import { api, type StatePatch } from './api';

/**
 * What happened to each episode and hasn't reached the server yet: one merged change per episode,
 * kept across reloads. The server keeps the latest by `at`, so sending twice or late is harmless.
 */
type Pending = Record<string, StatePatch>;

const KEY = 'outbox';
const read = (): Pending => JSON.parse(localStorage.getItem(KEY) ?? '{}');
const write = (pending: Pending): void => localStorage.setItem(KEY, JSON.stringify(pending));

let sending: Promise<void> | null = null;

export function record(episodeId: string, change: Omit<StatePatch, 'at'>): Promise<void> {
  return recordAll([episodeId], change);
}

export function recordAll(episodeIds: string[], change: Omit<StatePatch, 'at'>): Promise<void> {
  const pending = read();
  const at = new Date().toISOString();
  for (const id of episodeIds) pending[id] = { ...pending[id], ...change, at };
  write(pending);
  return flush();
}

export function flush(): Promise<void> {
  sending ??= send().finally(() => (sending = null));
  return sending;
}

async function send(): Promise<void> {
  for (;;) {
    const [next] = Object.entries(read());
    if (!next) return;
    const [episode_id, body] = next;
    try {
      const { response } = await api.PATCH('/api/episodes/{episode_id}/state', {
        params: { path: { episode_id } },
        body,
        keepalive: true,
      });
      // Signed out or a server problem: keep it for later. Other refusals won't change.
      if (response.status === 401 || response.status >= 500) return;
    } catch {
      return; // offline
    }
    const pending = read();
    if (pending[episode_id]?.at === body.at) delete pending[episode_id];
    write(pending);
  }
}

// Twice: an attempt already under way may be one that started offline and is about to fail.
addEventListener('online', () => void flush().then(flush));
