<script lang="ts">
  import { api, errorMessage, type Subscription } from '../lib/api';
  import Link from '../lib/Link.svelte';

  let subs: Subscription[] = $state([]);
  let error: string | null = $state(null);
  let adding = $state(false);
  let form = $state({ url: '', start: 'now' as 'now' | 'beginning' });


  async function load(): Promise<void> {
    const { data, error: e } = await api.GET('/api/subscriptions');
    subs = data ?? [];
    error = e ? errorMessage(e) : null;
  }

  $effect(() => {
    load();
  });

  async function add(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    adding = true;
    const { error: e } = await api.POST('/api/subscriptions', { body: form });
    adding = false;
    if (e) return void (error = errorMessage(e));
    form = { url: '', start: 'now' };
    error = null;
    await load();
  }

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
</script>

<main>
  <h1>Subscriptions</h1>

  <form class="stack-v" onsubmit={add}>
    <div class="row">
      <input type="url" inputmode="url" placeholder="Feed URL" required bind:value={form.url} />
      <button class="primary" disabled={adding}>{adding ? 'Adding…' : 'Add'}</button>
    </div>
    <div class="row muted">
      <label><input type="radio" value="now" bind:group={form.start} /> New episodes first, older ones as filler</label>
      <label><input type="radio" value="beginning" bind:group={form.start} /> In order from the beginning</label>
    </div>
  </form>
  <p class="small"><Link href="/import">Import from Apple Podcasts or another app</Link></p>
  {#if error}<p class="notice error">{error}</p>{/if}

  <h2>Your podcasts</h2>
  <p class="muted small">New episodes play in this order. Older ones take turns when there's nothing new.</p>
  <ul class="subs">
    {#each subs as sub, i (sub.id)}
      <li>
        <span class="rank">{i + 1}</span>
        {@render show(sub)}
        <span class="reorder">
          <button aria-label="Move up" disabled={i === 0} onclick={() => move(sub, -1)}>↑</button>
          <button aria-label="Move down" disabled={i === subs.length - 1} onclick={() => move(sub, 1)}>↓</button>
        </span>
      </li>
    {:else}
      <li class="muted">Nothing yet.</li>
    {/each}
  </ul>
</main>

{#snippet show(sub: Subscription)}
  {#if sub.feed.artwork_url}<img src={sub.feed.artwork_url} alt="" loading="lazy" referrerpolicy="no-referrer" />{/if}
  <span class="grow">
    <Link href="/subscriptions/{sub.id}">{sub.feed.title ?? sub.feed.url}</Link>
    <br /><span class="muted small">{sub.episode_count} episodes{#if sub.paused} · paused{/if}</span>
    {#if sub.feed.last_error}<br /><span class="error small">{sub.feed.last_error}</span>{/if}
  </span>
{/snippet}
