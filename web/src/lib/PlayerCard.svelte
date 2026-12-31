<script lang="ts">
  import Artwork from './Artwork.svelte';
  import { clock, duration } from './api';
  import { downloads } from './downloads.svelte';
  import Icon from './Icon.svelte';
  import { goToDetails, goToPodcast, markPlayed } from './marks.svelte';
  import Link from './Link.svelte';
  import MenuButton from './MenuButton.svelte';
  import { image, left, play, player, seekTo, skip, toggle, type Playable } from './player.svelte';

  /** What's playing, or what would play. */
  let { episode }: { episode: Playable } = $props();

  let loaded = $derived(player.episode?.episode_id === episode.episode_id);
  let position = $derived(loaded ? player.position : episode.position_s);
  let total = $derived((loaded && player.duration) || episode.duration_s || 0);
  let actions = $derived([
    { label: 'Mark as played', run: () => markPlayed(episode) },
    goToDetails(episode),
    goToPodcast(episode),
  ]);
  let playing = $derived(loaded && player.playing);
</script>

<section class="card player-card" aria-label="Player">
  <div class="row">
    <Artwork url={image(episode)} size={76} />
    <span class="grow">
      <span class="ellipsis muted">
        {episode.show_title}
        {#if downloads.has(episode.episode_id)}<Icon name="saved" size={14} label="On this device" />{/if}
      </span>
      <Link href="/episodes/{episode.episode_id}" class="title">{episode.title}</Link>
    </span>
    <MenuButton class="icon muted" label="More" {actions}>
      <Icon name="more" />
    </MenuButton>
  </div>
  {#if loaded && player.error}<p class="error small">{player.error}</p>{/if}
  <input
    type="range"
    aria-label="Position"
    min="0"
    max={total || 1}
    value={position}
    style:--done="{total ? (100 * position) / total : 0}%"
    disabled={!loaded}
    onchange={(e) => seekTo(e.currentTarget.valueAsNumber)}
  />
  <div class="row times small muted">
    <span class="grow">{clock(position)}</span>
    <span>{total ? `${duration(Math.max(60, left(episode)))} left` : ''}</span>
  </div>
  <div class="row controls">
    <button class="icon" aria-label="Back 15 seconds" disabled={!loaded} onclick={() => skip(-15)}>−15</button>
    <button
      class="primary round"
      aria-label="{playing ? 'Pause' : 'Play'} {episode.title}"
      onclick={() => (loaded ? toggle() : play(episode))}
    >
      {#if loaded && player.loading}…{:else}<Icon name={playing ? 'pause' : 'play'} size={30} />{/if}
    </button>
    <button class="icon" aria-label="Forward 30 seconds" disabled={!loaded} onclick={() => skip(30)}>+30</button>
  </div>
</section>
