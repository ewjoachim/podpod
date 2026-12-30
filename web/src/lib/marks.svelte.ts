import type { StackItem } from './api';
import type { Action } from './MenuButton.svelte';
import { player, refresh, stop } from './player.svelte';
import { record } from './outbox';
import { drop, playNext, stack } from './stack.svelte';

type Marked = { episode_id: string; title: string };

/** The last dismissed episode, so it can be undone. */
export const last = $state({ dismissed: null as Marked | null });

export async function dismiss({ episode_id, title }: Marked): Promise<void> {
  if (player.episode?.episode_id === episode_id) stop();
  last.dismissed = { episode_id, title };
  drop(episode_id);
  await record(episode_id, { status: 'dismissed' });
  await refresh();
}

/** The menu entry that puts an episode after the one playing, or takes that back. */
export function playNextAction(item: Omit<StackItem, 'section'>): Action {
  const { episode_id } = item;
  const asked = stack.items.some((i) => i.episode_id === episode_id && i.section === 'next');
  return {
    label: asked ? "Actually don't play next" : 'Play next',
    async run() {
      if (!asked) playNext({ ...item, section: 'next' }, player.episode?.episode_id);
      await record(episode_id, { play_next: !asked });
      await refresh();
    },
  };
}

/** Puts a finished or dismissed episode back in the stack. */
export async function reopen(episodeId: string): Promise<void> {
  if (last.dismissed?.episode_id === episodeId) last.dismissed = null;
  await record(episodeId, { status: 'open' });
  await refresh();
}
