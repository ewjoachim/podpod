import { logout } from './api';
import { clearDownloads } from './downloads.svelte';
import { flush } from './outbox';
import { stop } from './player.svelte';

/** Of this copy of the web app, which can be older than the server's when it comes from the offline cache. */
export const version: string = import.meta.env.VITE_VERSION ?? 'dev';

export async function signOut(): Promise<void> {
  stop();
  await flush();
  await logout();
  await clearDownloads();
  localStorage.clear();
  location.assign('/login');
}
