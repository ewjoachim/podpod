<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { api, errorMessage, type SearchResult } from '../lib/api';
  import PageTitle from '../lib/PageTitle.svelte';
  import { country } from '../lib/podcasts';
  import ResultList from '../lib/ResultList.svelte';
  import { restoreScroll } from '../lib/router.svelte';
  import SearchField from '../lib/SearchField.svelte';
  import { tick } from 'svelte';

  let { query }: { query: string } = $props();

  let results: SearchResult[] | null = $state(null);
  let error: string | null = $state(null);

  async function search(): Promise<void> {
    try {
      const { data, error: e } = await api.GET('/api/search', { params: { query: { q: query, country } } });
      results = data ?? null;
      error = e ? errorMessage(e) : null;
      await tick();
      restoreScroll();
    } catch {
      error = m.no_connection();
    }
  }

  $effect(() => {
    if (query) void search();
  });
</script>

<main>
  <PageTitle title={m.add_a_podcast()} back="/subscriptions" />
  <SearchField value={query} />
  {#if error}<p class="notice error">{error}</p>
  {:else if results}<ResultList {results} />
  {:else if query}<p class="muted">{m.searching()}</p>{/if}
</main>
