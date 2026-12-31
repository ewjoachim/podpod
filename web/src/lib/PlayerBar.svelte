<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { duration } from './api';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import { left, player, skip, toggle } from './player.svelte';
</script>

{#if player.episode}
  <section class="player-bar" aria-label={m.player()}>
    <progress aria-label={m.position()} max={player.duration || 1} value={player.position}></progress>
    <div class="row">
      <Link href="/" class="grow">
        <strong class="ellipsis">{player.episode.title}</strong>
        <span class={['ellipsis', 'small', player.error ? 'error' : 'muted']}>
          {player.error ?? (player.duration ? m.time_left({ time: duration(Math.max(60, left(player.episode))) }) : '')}
        </span>
      </Link>
      <button class="icon" aria-label={m.back_15()} onclick={() => skip(-15)}>−15</button>
      <button class="primary round" aria-label={(player.playing ? m.pause_title : m.play_title)({ title: player.episode.title })} onclick={toggle}>
        {#if player.loading}…{:else}<Icon name={player.playing ? 'pause' : 'play'} size={26} />{/if}
      </button>
      <button class="icon" aria-label={m.forward_30()} onclick={() => skip(30)}>+30</button>
    </div>
  </section>
{/if}
