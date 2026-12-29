import { api, type StackItem } from './api';
import { flush } from './outbox';

export const stack = $state({ items: [] as StackItem[], total: 0, loaded: false });

/** Sends what the server doesn't know yet first, so the order takes it into account. */
export async function loadStack(): Promise<void> {
  try {
    await flush();
    const { data } = await api.GET('/api/stack');
    if (data) Object.assign(stack, { ...data, loaded: true });
  } catch {
    // Offline: the last known order still holds.
  }
}
