<script lang="ts">
  import { duration } from './api';
  import { downloads } from './downloads.svelte';
  import { mark } from './marks.svelte';
  import { play, player, toggle, type Playable } from './player.svelte';

  type Props = { episode: Playable; done?: boolean; dim?: boolean; note?: string; showName?: boolean; onmark?: () => void };
  let { episode, done = false, dim = false, note, showName = false, onmark }: Props = $props();

  let current = $derived(player.episode?.episode_id === episode.episode_id);
  let position = $derived(current ? player.position : episode.position_s);
  let left = $derived(episode.duration_s && !done && position > 0 ? Math.max(60, episode.duration_s - position) : null);
  let meta = $derived(
    [
      showName && episode.show_title,
      new Date(episode.pub_date).toLocaleDateString(),
      left ? `${duration(left)} left` : duration(episode.duration_s),
      note,
      downloads.has(episode.episode_id) && 'on this device',
    ]
      .filter(Boolean)
      .join(' · '),
  );

  async function set(as: 'played' | 'dismissed' | 'open'): Promise<void> {
    await mark(episode, as);
    onmark?.();
  }
</script>

<li class={{ dim, current }}>
  <button
    class="round"
    aria-label={current && player.playing ? `Pause ${episode.title}` : `Play ${episode.title}`}
    onclick={() => (current ? toggle() : play(episode))}>{current && player.playing ? '❚❚' : '▶'}</button
  >
  <span class="grow">
    {episode.title}
    <br /><span class="muted small">{meta}</span>
  </span>
  <span class="nowrap">
    {#if done}
      <button class="link small" onclick={() => set('open')}>Undo</button>
    {:else}
      <button class="icon" title="Mark as played" aria-label="Mark as played" onclick={() => set('played')}>✓</button>
      <button class="icon" title="Dismiss" aria-label="Dismiss" onclick={() => set('dismissed')}>✕</button>
    {/if}
  </span>
</li>
