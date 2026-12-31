<script lang="ts">
  import { api, errorMessage, type SearchResult } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import Icon from '../lib/Icon.svelte';
  import PageTitle from '../lib/PageTitle.svelte';
  import { navigate } from '../lib/router.svelte';
  import SearchField from '../lib/SearchField.svelte';

  let { query }: { query: string } = $props();

  type Choice = Pick<SearchResult, 'feed_url' | 'title'> & Partial<SearchResult>;

  let results: SearchResult[] | null = $state(null);
  let chosen: Choice | null = $state(null);
  let start: 'now' | 'beginning' = $state('now');
  let error: string | null = $state(null);
  let busy = $state(false);

  $effect(() => {
    if (/^\S+[.:/]\S+$/.test(query)) chosen = { feed_url: query, title: query };
    else if (query) void search();
  });

  async function search(): Promise<void> {
    busy = true;
    const country = new Intl.Locale(navigator.language).region;
    const { data, error: e } = await api.GET('/api/search', { params: { query: { q: query, country } } });
    busy = false;
    error = e ? errorMessage(e) : null;
    results = data ?? null;
  }

  function choose(result: Choice | null): void {
    chosen = result;
    start = 'now';
    error = null;
  }

  async function add(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    busy = true;
    const { error: e } = await api.POST('/api/subscriptions', { body: { url: chosen!.feed_url, start } });
    busy = false;
    if (e) {
      const hint = results ? ' Try pasting the address of its web page.' : '';
      return void (error = errorMessage(e) + hint);
    }
    navigate('/subscriptions');
  }
</script>

<main>
  <PageTitle title="Add a podcast" back="/subscriptions" />
  <SearchField value={query} />
  {#if error}<p class="notice error">{error}</p>{/if}

  {#if chosen}
    <form class="card choice" onsubmit={add}>
      <div class="row">
        {#if chosen.artwork_url}<Artwork url={chosen.artwork_url} size={50} />{/if}
        <span class="grow break"><strong>{chosen.title}</strong><br /><span class="muted small">{chosen.author ?? ''}</span></span>
        <button type="button" class="icon muted" aria-label="Cancel" onclick={() => choose(null)}><Icon name="close" /></button>
      </div>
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
  {:else if busy}
    <p class="muted">Searching…</p>
  {/if}

  <ul class="shows">
    {#each results?.filter((r) => r.feed_url !== chosen?.feed_url) ?? [] as result (result.feed_url)}
      <li>
        <Artwork url={result.artwork_url} size={50} />
        <span class="grow">
          <strong class="ellipsis">{result.title}</strong>
          <span class="ellipsis muted small">{result.author ?? ''}</span>
        </span>
        <button aria-label="Add {result.title}" disabled={busy} onclick={() => choose(result)}>Add</button>
      </li>
    {:else}
      {#if results && !chosen}<li class="muted">No results</li>{/if}
    {/each}
  </ul>
</main>
