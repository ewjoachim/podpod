import createClient from 'openapi-fetch';
import type { components, paths } from './api-types';

export type Me = components['schemas']['MeOut'];
export type AdminUser = components['schemas']['AdminUserOut'];
export type Invite = components['schemas']['InviteOut'];
export type InviteCreated = components['schemas']['InviteCreated'];
export type Provider = components['schemas']['ProviderOut'];

// Same origin as the server: the session cookie goes along by itself.
export const api = createClient<paths>({ baseUrl: '' });

export async function logout(): Promise<void> {
  await fetch('/auth/logout', { method: 'POST' });
}

/** FastAPI errors are {detail: string} (or a validation list); show something readable. */
export function errorMessage(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === 'string') return detail;
  return 'Something went wrong.';
}

export type Subscription = components['schemas']['SubscriptionOut'];
export type SubscriptionPatch = components['schemas']['SubscriptionPatch'];
export type SearchResult = components['schemas']['SearchResult'];
export type Podcast = components['schemas']['PodcastOut'];
export type EpisodeDetails = components['schemas']['EpisodeDetails'];
export type StackItem = components['schemas']['StackItem'];
export type StatePatch = components['schemas']['StatePatch'];
export type Episode = components['schemas']['EpisodeOut'];

export function duration(seconds: number | null | undefined): string {
  if (!seconds) return '';
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, '0')}` : `${m} min`;
}

export function clock(seconds: number): string {
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  const two = (n: number): string => String(n).padStart(2, '0');
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

/** The year only shows when it isn't this one. */
export function day(iso: string, month: 'long' | 'short' = 'long'): string {
  const date = new Date(iso);
  const year = date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric';
  return date.toLocaleDateString(undefined, { day: 'numeric', month, year });
}
