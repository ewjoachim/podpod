import { m } from '../paraglide/messages.js';
import type { StackItem } from './api';
import type { Action } from './MenuButton.svelte';
import { moveOn, player, refresh } from './player.svelte';
import { navigate } from './router.svelte';
import { record } from './outbox';
import { drop, playNext, stack } from './stack.svelte';

type Marked = { episode_id: string; title: string };

/** The last episode marked as played by hand, so it can be undone. */
export const last = $state({ played: null as Marked | null });

export async function markPlayed({ episode_id, title }: Marked): Promise<void> {
  if (player.episode?.episode_id === episode_id) moveOn();
  last.played = { episode_id, title };
  drop(episode_id);
  await record(episode_id, { status: 'played' });
  await refresh();
}

/** The menu entry that puts an episode after the one playing, or takes that back. A played one is put back first. */
export function playNextAction(item: Omit<StackItem, 'section'>, played = false): { label: string; run: () => Promise<void> } {
  const { episode_id } = item;
  const asked = stack.items.some((i) => i.episode_id === episode_id && i.section === 'next');
  return {
    label: asked ? m.dont_play_next() : m.play_next(),
    async run() {
      if (!asked) playNext({ ...item, section: 'next' }, player.episode?.episode_id);
      if (last.played?.episode_id === episode_id) last.played = null;
      await record(episode_id, { play_next: !asked, ...(played && { status: 'open' as const }) });
      await refresh();
    },
  };
}

/** The menu entries that open an episode's page and its podcast's. */
export const goToDetails = ({ episode_id }: { episode_id: string }): Action => ({
  label: m.details(),
  run: () => navigate(`/episodes/${episode_id}`),
});
export const goToPodcast = ({ subscription_id }: { subscription_id: string }): Action => ({
  label: m.go_to_podcast(),
  run: () => navigate(`/subscriptions/${subscription_id}`),
});

/** Puts a played episode back in the stack. */
export async function reopen(episodeId: string): Promise<void> {
  if (last.played?.episode_id === episodeId) last.played = null;
  await record(episodeId, { status: 'open' });
  await refresh();
}
