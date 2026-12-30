import { api, type StackItem } from './api';
import { flush } from './outbox';

const KEY = 'stack';

/** Starts as the last known stack, which is what plays offline. */
export const stack = $state({
  items: [] as StackItem[],
  total: 0,
  loaded: false,
  ...(JSON.parse(localStorage.getItem(KEY) ?? '{}') as { items?: StackItem[]; total?: number }),
});

/** Takes an episode off the list right away; the server's answer, when there is one, replaces it. */
export function drop(episodeId: string): void {
  replace(stack.items.filter((i) => i.episode_id !== episodeId));
}

/** Puts an episode right after the one playing and those already asked for, until the server answers. */
export function playNext(item: StackItem, playing: string | undefined): void {
  const rest = stack.items.filter((i) => i.episode_id !== item.episode_id);
  const before = rest.filter((i) => i.episode_id === playing || i.section === 'next');
  replace([...before, { ...item, section: 'next' }, ...rest.filter((i) => !before.includes(i))]);
}

function replace(items: StackItem[]): void {
  stack.items = items;
  localStorage.setItem(KEY, JSON.stringify({ items, total: stack.total }));
}

/** Sends what the server doesn't know yet first, so the order takes it into account. */
export async function loadStack(): Promise<void> {
  try {
    await flush();
    const { data } = await api.GET('/api/stack');
    if (!data) return;
    Object.assign(stack, { ...data, loaded: true });
    localStorage.setItem(KEY, JSON.stringify(data));
  } catch {
    // Offline: the last known order still holds.
  }
}
