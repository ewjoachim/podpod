<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { tick } from 'svelte';
  import { api, errorMessage, type SearchResult } from '../lib/api';
  import Icon from '../lib/Icon.svelte';
  import { country } from '../lib/podcasts';
  import ResultList from '../lib/ResultList.svelte';
  import { back, restoreScroll } from '../lib/router.svelte';

  let { name, url }: { name: string; url: string } = $props();

  let results: SearchResult[] | null = $state(null);
  let error: string | null = $state(null);

  async function load(): Promise<void> {
    try {
      const { data, error: e } = await api.GET('/api/search/creator', { params: { query: { name, feed_url: url, country } } });
      results = data ?? null;
      error = e ? errorMessage(e) : null;
      await tick();
      restoreScroll();
    } catch {
      error = m.no_connection();
    }
  }

  $effect(() => {
    void load();
  });
</script>

<main>
  <header class="row page-title">
    <button class="icon" aria-label={m.back()} onclick={() => back('/subscriptions')}><Icon name="back" size={24} /></button>
    <h1>{name}</h1>
  </header>
  {#if error}<p class="notice error">{error}</p>
  {:else if results}<ResultList {results} />
  {:else}<p class="muted">{m.searching()}</p>{/if}
</main>
