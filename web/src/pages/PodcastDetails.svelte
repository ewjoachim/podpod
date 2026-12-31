<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { api, day, duration, errorMessage, type Podcast } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { categoryName, creatorPath } from '../lib/podcasts';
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
      if (e) error = errorMessage(e) + (name ? ` ${m.paste_address()}` : '');
    } catch {
      error = m.no_connection();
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
      error = m.no_connection();
    }
    busy = false;
  }

  $effect(() => {
    void load();
  });
</script>

<main>
  <button class="icon back" aria-label={m.back()} onclick={() => back('/subscriptions')}><Icon name="back" size={24} /></button>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if podcast}
    <header class="episode-header">
      <Artwork url={podcast.artwork_url} size={160} />
      <div>
        <h1>{podcast.title ?? podcast.feed_url}</h1>
        {#if podcast.author}
          <Link href={creatorPath(podcast.author, podcast.feed_url)} class="link">{podcast.author}</Link>
        {/if}
        {#if podcast.link}
          <p class="small"><a class="link" href={podcast.link} target="_blank" rel="noopener noreferrer">{m.website()}</a></p>
        {/if}
        {#if podcast.categories.length}
          <p class="muted small">{podcast.categories.map(categoryName).join(' · ')}</p>
        {/if}
      </div>
    </header>
    {#if podcast.subscription_id}
      <Link href="/subscriptions/{podcast.subscription_id}" class="button">{m.go_to_episodes()}</Link>
    {:else}
      <form class="card choice" onsubmit={add}>
        <label>
          <input type="radio" value="now" bind:group={start} />
          <span><strong>{m.from_today()}</strong><br /><span class="muted small">{m.from_today_note()}</span></span>
        </label>
        <label>
          <input type="radio" value="beginning" bind:group={start} />
          <span><strong>{m.from_beginning()}</strong><br /><span class="muted small">{m.from_beginning_note()}</span></span>
        </label>
        <button class="primary wide" disabled={busy}>{busy ? m.adding() : m.add()}</button>
      </form>
    {/if}
    <!-- The server only lets text, simple layout and links through. -->
    {#if podcast.description_html}<div class="notes">{@html podcast.description_html}</div>{/if}
    {#if !podcast.subscription_id && podcast.latest.length}
      <h2>{m.latest_episodes()}</h2>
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
    <p class="muted">{m.loading()}</p>
  {/if}
</main>
