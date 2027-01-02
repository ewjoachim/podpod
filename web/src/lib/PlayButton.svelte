<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Icon from './Icon.svelte';
  import { current, play, player, toggle, type Playable } from './player.svelte';

  let { episode, size }: { episode: Playable; size: number } = $props();

  let { loaded, playing } = $derived(current(episode));
</script>

<button
  class="primary round"
  aria-label={(playing ? m.pause_title : m.play_title)({ title: episode.title })}
  onclick={() => (loaded ? toggle() : play(episode))}
>
  {#if loaded && player.loading}…{:else}<Icon name={playing ? 'pause' : 'play'} {size} />{/if}
</button>
