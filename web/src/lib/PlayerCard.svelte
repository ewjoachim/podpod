<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Artwork from './Artwork.svelte';
  import { clock, day, duration } from './api';
  import { downloads } from './downloads.svelte';
  import Icon from './Icon.svelte';
  import { goToDetails, goToPodcast, markPlayed } from './marks.svelte';
  import Link from './Link.svelte';
  import MenuButton from './MenuButton.svelte';
  import { current, image, left, player, seekTo, skip, type Playable } from './player.svelte';
  import PlayButton from './PlayButton.svelte';

  /** What's playing, or what would play. */
  let { episode, menu = true }: { episode: Playable; menu?: boolean } = $props();

  let { loaded, position, total } = $derived(current(episode));
  let actions = $derived([
    { label: m.mark_as_played(), run: () => markPlayed(episode) },
    goToDetails(episode),
    goToPodcast(episode),
  ]);
</script>

<section class="card player-card" aria-label={menu ? m.player() : undefined}>
  <div class="row">
    <Artwork url={image(episode)} size={76} />
    <span class="grow">
      <span class="ellipsis muted">
        {episode.show_title}
        {#if downloads.has(episode.episode_id)}<Icon name="saved" size={14} label={m.on_this_device()} />{/if}
      </span>
      <Link href="/episodes/{episode.episode_id}" class="title">{episode.title}</Link>
      {#if !menu}<span class="muted small">{day(episode.pub_date)}</span>{/if}
    </span>
    {#if menu}<MenuButton class="icon muted" label={m.more()} {actions}><Icon name="more" /></MenuButton>{/if}
  </div>
  {#if loaded && player.error}<p class="error small">{player.error}</p>{/if}
  <input
    type="range"
    aria-label={m.position()}
    min="0"
    max={total || 1}
    value={position}
    style:--done="{total ? (100 * position) / total : 0}%"
    disabled={!loaded}
    onchange={(e) => seekTo(e.currentTarget.valueAsNumber)}
  />
  <div class="row times small muted">
    <span class="grow">{clock(position)}</span>
    <span>{total ? m.time_left({ time: duration(Math.max(60, left(episode))) }) : ''}</span>
  </div>
  <div class="row controls">
    <button class="icon" aria-label={m.back_15()} disabled={!loaded} onclick={() => skip(-15)}>−15</button>
    <PlayButton {episode} size={30} />
    <button class="icon" aria-label={m.forward_30()} disabled={!loaded} onclick={() => skip(30)}>+30</button>
  </div>
</section>
