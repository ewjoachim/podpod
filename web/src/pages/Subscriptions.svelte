<script lang="ts">
  import { api, errorMessage, logout, type Me, type Subscription } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import { clearDownloads } from '../lib/downloads.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { flush } from '../lib/outbox';
  import { stop } from '../lib/player.svelte';
  import SearchField from '../lib/SearchField.svelte';

  let { me }: { me: Me } = $props();
  let subs: Subscription[] = $state([]);
  let error: string | null = $state(null);
  let reordering = $state(false);

  async function load(): Promise<void> {
    const { data, error: e } = await api.GET('/api/subscriptions');
    subs = data ?? [];
    error = e ? errorMessage(e) : null;
  }

  $effect(() => {
    load();
  });

  /** Move within the list: one request, the server writes one row. */
  async function move(sub: Subscription, delta: -1 | 1): Promise<void> {
    const i = subs.indexOf(sub);
    const j = i + delta;
    if (j < 0 || j >= subs.length) return;
    // Moving up = placing after the item two above (or first); down = after the next one.
    const after = delta === -1 ? (subs[j - 1]?.id ?? null) : subs[j]!.id;
    await api.POST('/api/subscriptions/{subscription_id}/move', {
      params: { path: { subscription_id: sub.id } },
      body: { after_id: after },
    });
    await load();
  }

  async function signOut(): Promise<void> {
    stop();
    await flush();
    await logout();
    await clearDownloads();
    localStorage.clear();
    location.assign('/login');
  }
</script>

<main>
  <h1>Podcasts</h1>
  <SearchField />
  {#if error}<p class="notice error">{error}</p>{/if}

  {#if subs.length}
    <div class="row heading">
      <h2 class="grow">Your order</h2>
      <button class="link" onclick={() => (reordering = !reordering)}>{reordering ? 'Done' : 'Reorder'}</button>
    </div>
    <p class="muted small">New episodes play in this order. Older ones take turns when there’s nothing new.</p>
  {/if}
  <ol class="shows">
    {#each subs as sub, i (sub.id)}
      <li class={hue(sub.id)}>
        {#if reordering}
          {@render show(sub, i)}
          <button aria-label="Move up" disabled={i === 0} onclick={() => move(sub, -1)}>↑</button>
          <button aria-label="Move down" disabled={i === subs.length - 1} onclick={() => move(sub, 1)}>↓</button>
        {:else}
          <Link href="/subscriptions/{sub.id}" class="row">
            {@render show(sub, i)}
            {#if sub.new_count && !sub.paused}<strong class="small nowrap">{sub.new_count} new</strong>{/if}
            <span class="muted"><Icon name="next" size={18} /></span>
          </Link>
        {/if}
      </li>
    {/each}
  </ol>

  <p class="row links">
    <Link href="/import">Import from another app</Link>
    {#if me.is_admin}<Link href="/admin">Admin</Link>{/if}
    <button class="link" onclick={signOut}>Sign out</button>
  </p>
</main>

{#snippet show(sub: Subscription, i: number)}
  <span class="rank muted">{i + 1}</span>
  <Artwork url={sub.feed.artwork_url} size={50} />
  <span class="grow">
    <strong class="ellipsis show-name">{sub.feed.title ?? sub.feed.url}</strong>
    <span class="muted small">{sub.episode_count} episodes{sub.paused ? ' · paused' : ''}</span>
    {#if sub.feed.last_error}<span class="error small">{sub.feed.last_error}</span>{/if}
  </span>
{/snippet}
