<script lang="ts">
  import { api, day, duration, errorMessage, type Podcast } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { back, navigate } from '../lib/router.svelte';

  let { url, name }: { url: string; name: string } = $props();

  let podcast: Podcast | undefined = $state();
  let start: 'now' | 'beginning' = $state('now');
  let error: string | null = $state(null);
  let busy = $state(false);

  async function load(): Promise<void> {
    try {
      const { data, error: e } = await api.GET('/api/podcasts', { params: { query: { url } } });
      podcast = data;
      if (e) error = errorMessage(e) + (name ? ' Try pasting the address of its web page.' : '');
    } catch {
      error = 'No connection.';
    }
  }

  async function add(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    busy = true;
    try {
      const { error: e } = await api.POST('/api/subscriptions', { body: { url: podcast!.feed_url, start } });
      if (e) error = errorMessage(e);
      else navigate('/subscriptions');
    } catch {
      error = 'No connection.';
    }
    busy = false;
  }

  $effect(() => {
    void load();
  });
</script>

<main>
  <button class="icon back" aria-label="Back" onclick={() => back('/subscriptions')}><Icon name="back" size={24} /></button>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if podcast}
    <header class="episode-header">
      <Artwork url={podcast.artwork_url} size={160} />
      <div>
        <h1>{podcast.title ?? podcast.feed_url}</h1>
        {#if podcast.author}
          <Link href="/creator?{new URLSearchParams({ name: podcast.author, url: podcast.feed_url })}" class="link">{podcast.author}</Link>
        {/if}
        {#if podcast.link}
          <p class="small"><a class="link" href={podcast.link} target="_blank" rel="noopener noreferrer">Website</a></p>
        {/if}
      </div>
    </header>
    {#if podcast.subscription_id}
      <Link href="/subscriptions/{podcast.subscription_id}" class="button">Go to episodes</Link>
    {:else}
      <form class="card choice" onsubmit={add}>
        <label>
          <input type="radio" value="now" bind:group={start} />
          <span><strong>Follow from today</strong><br /><span class="muted small">New episodes in order, then older episodes when there’s nothing new</span></span>
        </label>
        <label>
          <input type="radio" value="beginning" bind:group={start} />
          <span><strong>Follow from the beginning</strong><br /><span class="muted small">Every episode in order</span></span>
        </label>
        <button class="primary wide" disabled={busy}>{busy ? 'Adding…' : 'Add'}</button>
      </form>
    {/if}
    <!-- The server only lets text, simple layout and links through. -->
    {#if podcast.description_html}<div class="notes">{@html podcast.description_html}</div>{/if}
    {#if !podcast.subscription_id && podcast.latest.length}
      <h2>Latest episodes</h2>
      <ul class="latest">
        {#each podcast.latest as episode}
          <li>
            {episode.title}<br />
            <span class="muted small">{[episode.pub_date && day(episode.pub_date), duration(episode.duration_s)].filter(Boolean).join(' · ')}</span>
          </li>
        {/each}
      </ul>
    {/if}
  {:else if !error}
    {#if name}<h1>{name}</h1>{/if}
    <p class="muted">Loading…</p>
  {/if}
</main>
