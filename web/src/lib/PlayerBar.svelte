<script lang="ts">
  import { duration } from './api';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import { left, player, skip, toggle } from './player.svelte';
</script>

{#if player.episode}
  <section class="player-bar" aria-label="Player">
    <progress aria-label="Position" max={player.duration || 1} value={player.position}></progress>
    <div class="row">
      <Link href="/" class="grow">
        <strong class="ellipsis">{player.episode.title}</strong>
        <span class={['ellipsis', 'small', player.error ? 'error' : 'muted']}>
          {player.error ?? (player.duration ? `${duration(Math.max(60, left(player.episode)))} left` : '')}
        </span>
      </Link>
      <button class="icon" aria-label="Back 15 seconds" onclick={() => skip(-15)}>−15</button>
      <button class="primary round" aria-label="{player.playing ? 'Pause' : 'Play'} {player.episode.title}" onclick={toggle}>
        {#if player.loading}…{:else}<Icon name={player.playing ? 'pause' : 'play'} size={26} />{/if}
      </button>
      <button class="icon" aria-label="Forward 30 seconds" onclick={() => skip(30)}>+30</button>
    </div>
  </section>
{/if}
