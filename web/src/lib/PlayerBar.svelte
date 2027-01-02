<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Artwork from './Artwork.svelte';
  import { duration } from './api';
  import { current, image, left, player, skip, type Playable } from './player.svelte';
  import PlayButton from './PlayButton.svelte';
  import PlayerSheet from './PlayerSheet.svelte';

  /** What's playing, or what would play. */
  let { episode }: { episode: Playable } = $props();

  let open = $state(false);
  let { loaded, position, total } = $derived(current(episode));
  let error = $derived(loaded ? player.error : null);
</script>

<section class="player-bar" aria-label={m.player()}>
  <progress aria-label={m.position()} max={total || 1} value={position}></progress>
  <div class="row">
    <button class="row grow open" aria-haspopup="dialog" onclick={() => (open = true)}>
      <Artwork url={image(episode)} size={50} />
      <span class="grow">
        <span class="marquee"><span style:animation-duration="{Math.max(6, episode.title.length * 0.2)}s">{episode.title}</span></span>
        <span class={['ellipsis', 'small', error ? 'error' : 'muted']}>
          {error ?? (total ? m.time_left({ time: duration(Math.max(60, left(episode))) }) : '')}
        </span>
      </span>
    </button>
    <button class="icon" aria-label={m.back_15()} disabled={!loaded} onclick={() => skip(-15)}>−15</button>
    <PlayButton {episode} size={26} />
    <button class="icon" aria-label={m.forward_30()} disabled={!loaded} onclick={() => skip(30)}>+30</button>
  </div>
</section>
{#if open}<PlayerSheet {episode} onclose={() => (open = false)} />{/if}
