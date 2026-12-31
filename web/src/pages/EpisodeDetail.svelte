<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { api, day, duration, errorMessage, type EpisodeDetails } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { markPlayed, playNextAction, reopen } from '../lib/marks.svelte';
  import { image, left, play, player, refresh, toggle } from '../lib/player.svelte';
  import { back } from '../lib/router.svelte';

  let { id }: { id: string } = $props();
  let episode: EpisodeDetails | undefined = $state();
  let error: string | null = $state(null);

  let loaded = $derived(player.episode?.episode_id === id);
  let playNext = $derived(episode && playNextAction(episode, episode.status !== 'open'));

  async function load(): Promise<void> {
    try {
      const { data, error: e } = await api.GET('/api/episodes/{episode_id}', { params: { path: { episode_id: id } } });
      if (data) episode = { ...data, position_s: data.status === 'completed' ? 0 : data.position_s };
      error = e ? errorMessage(e) : null;
    } catch {
      error = m.no_connection();
    }
  }

  $effect(() => {
    void load();
    void refresh();
  });
</script>

<main>
  <button class="icon back" aria-label={m.back()} onclick={() => back('/')}><Icon name="back" size={24} /></button>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if episode && playNext}
    <header class="episode-header">
      <Artwork url={image(episode)} size={160} />
      <div>
        <h1>{episode.title}</h1>
        <Link href="/subscriptions/{episode.subscription_id}" class="link">{episode.show_title ?? m.podcast()}</Link>
        <p class="muted small">
          {[
            day(episode.pub_date),
            episode.status === 'open' && (loaded || episode.position_s > 0)
              ? m.time_left({ time: duration(Math.max(60, left(episode))) })
              : duration(episode.duration_s),
            episode.is_video && m.video(),
          ]
            .filter(Boolean)
            .join(' · ')}
          {#if episode.status !== 'open'}<span class="pill">{m.played()}</span>{/if}
        </p>
      </div>
    </header>
    <div class="row buttons">
      <button class="primary" onclick={() => (loaded ? toggle() : play(episode!))}>
        {loaded && player.playing ? m.pause() : m.play()}
      </button>
      {#if !episode.is_video && !episode.paused && !loaded}
        <button onclick={() => playNext.run().then(load)}>{playNext.label}</button>
      {/if}
      {#if episode.status !== 'open'}
        <button onclick={() => reopen(id).then(load)}>{m.put_back()}</button>
      {:else}
        <button onclick={() => markPlayed(episode!).then(load)}>{m.mark_as_played()}</button>
      {/if}
    </div>
    <!-- The server only lets text, simple layout and links through. -->
    {#if episode.description_html}<div class="notes">{@html episode.description_html}</div>{/if}
  {/if}
</main>
