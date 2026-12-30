<script lang="ts">
  import { player, seekTo, skip, toggle } from './player.svelte';

  const clock = (s: number): string => {
    const [h, m, sec] = [Math.floor(s / 3600), Math.floor(s / 60) % 60, Math.floor(s) % 60];
    const two = (n: number) => String(n).padStart(2, '0');
    return h ? `${h}:${two(m)}:${two(sec)}` : `${m}:${two(sec)}`;
  };
</script>

{#if player.episode}
  <section class="player" aria-label="Player">
    <div class="row">
      {#if player.episode.artwork_url}
        <img src={player.episode.artwork_url} alt="" referrerpolicy="no-referrer" />
      {/if}
      <span class="grow">
        <span class="ellipsis">{player.episode.title}</span>
        <span class={['ellipsis', 'small', player.error ? 'error' : 'muted']}>
          {player.error ?? player.episode.show_title}
        </span>
      </span>
      <button aria-label="Back 15 seconds" onclick={() => skip(-15)}>−15</button>
      <button class="primary" aria-label={player.playing ? 'Pause' : 'Play'} onclick={toggle}>
        {player.loading ? '…' : player.playing ? '❚❚' : '▶'}
      </button>
      <button aria-label="Forward 30 seconds" onclick={() => skip(30)}>+30</button>
    </div>
    <div class="row small muted times">
      <span>{clock(player.position)}</span>
      <input
        type="range"
        class="grow"
        aria-label="Position"
        min="0"
        max={player.duration || 1}
        value={player.position}
        onchange={(e) => seekTo(e.currentTarget.valueAsNumber)}
      />
      <span>−{clock(Math.max(0, player.duration - player.position))}</span>
    </div>
  </section>
{/if}
