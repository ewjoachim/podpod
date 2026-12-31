<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import type { SearchResult } from './api';
  import Artwork from './Artwork.svelte';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import { podcastPath } from './podcasts';

  let { results }: { results: SearchResult[] } = $props();
</script>

<ul class="shows">
  {#each results as result (result.feed_url)}
    <li class="show">
      <Link href={podcastPath(result.feed_url, result.title)} class="row">
        <Artwork url={result.artwork_url} size={50} />
        <span class="grow">
          <strong class="ellipsis show-name">{result.title}</strong>
          <span class="ellipsis muted small">{result.author ?? ''}</span>
        </span>
        <span class="muted"><Icon name="next" size={18} /></span>
      </Link>
    </li>
  {:else}
    <li class="muted">{m.no_results()}</li>
  {/each}
</ul>
