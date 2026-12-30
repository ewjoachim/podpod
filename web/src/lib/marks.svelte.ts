import { player, refresh, stop } from './player.svelte';
import { record } from './outbox';
import { drop } from './stack.svelte';

type Mark = 'played' | 'dismissed' | 'open';

/** The last mark, so it can be undone. */
export const lastMark = $state({ episodeId: null as string | null, title: '', mark: 'open' as Mark });

export async function mark(episode: { episode_id: string; title: string }, as: Mark): Promise<void> {
  if (as !== 'open' && player.episode?.episode_id === episode.episode_id) stop();
  Object.assign(lastMark, { episodeId: as === 'open' ? null : episode.episode_id, title: episode.title, mark: as });
  if (as !== 'open') drop(episode.episode_id);
  await record(episode.episode_id, { status: as });
  await refresh();
}
