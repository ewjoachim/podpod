<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Artwork from './Artwork.svelte';
  import { duration } from './api';
  import { current, image, left, player, type Playable } from './player.svelte';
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
        <span class="title">{episode.title}</span>
        <span class={['ellipsis', 'small', error ? 'error' : 'muted']}>
          {error ?? (total ? m.time_left({ time: duration(Math.max(60, left(episode))) }) : '')}
        </span>
      </span>
    </button>
    <PlayButton {episode} size={26} />
  </div>
</section>
{#if open}<PlayerSheet {episode} onclose={() => (open = false)} />{/if}
