<script lang="ts">
  import { api, duration, errorMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import { navigate } from '../lib/router.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let dates = $state({ pivot: '', oldest: '' });
  let error: string | null = $state(null);
  let busy = $state(false);
  const path = () => ({ params: { path: { subscription_id: id } } });

  async function load(): Promise<void> {
    const [s, e] = await Promise.all([
      api.GET('/api/subscriptions'),
      api.GET('/api/subscriptions/{subscription_id}/episodes', {
        ...path(),
      }),
    ]);
    sub = s.data?.find((x) => x.id === id);
    dates = { pivot: toInput(sub?.pivot_at), oldest: toInput(sub?.oldest_at) };
    episodes = e.data ?? [];
    error = e.error ? errorMessage(e.error) : null;
  }

  $effect(() => {
    load();
  });

  async function patch(body: SubscriptionPatch): Promise<void> {
    await api.PATCH('/api/subscriptions/{subscription_id}', { ...path(), body });
    await load();
  }

  /** Only sends what changed: the stored pivot has a time of day that the date field doesn't show. */
  async function saveDates(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const body: SubscriptionPatch = {};
    if (dates.pivot !== toInput(sub?.pivot_at)) body.pivot_at = fromInput(dates.pivot);
    if (dates.oldest !== toInput(sub?.oldest_at)) body.oldest_at = fromInput(dates.oldest);
    await patch(body);
  }

  async function refresh(): Promise<void> {
    busy = true;
    await api.POST('/api/subscriptions/{subscription_id}/refresh', path());
    busy = false;
    await load();
  }

  async function unsubscribe(): Promise<void> {
    if (!confirm(`Unsubscribe from ${sub?.feed.title}? Your listening history for it is kept.`)) return;
    await api.DELETE('/api/subscriptions/{subscription_id}', path());
    navigate('/subscriptions');
  }

  // <input type="date"> wants YYYY-MM-DD, which is how Swedish writes dates.
  const toInput = (iso?: string | null): string => (iso ? new Date(iso).toLocaleDateString('sv-SE') : '');
  const fromInput = (day: string): string | null => (day ? new Date(`${day}T00:00`).toISOString() : null);
  const date = (iso: string): string => new Date(iso).toLocaleDateString();
  const meta = (ep: Episode): string =>
    [date(ep.pub_date), duration(ep.duration_s), ep.is_video && 'video', ep.gone_from_feed && 'gone from feed']
      .filter(Boolean)
      .join(' · ');
  const SECTIONS = [
    { side: 'new', title: 'New', note: 'Oldest first.' },
    { side: 'old', title: 'Older', note: "Newest first, when no podcast has anything new." },
    { side: 'too_old', title: 'Left out', note: 'Older than your limit.' },
  ] as const;
  let sections = $derived(SECTIONS.map((s) => ({ ...s, list: episodes.filter((ep) => ep.side === s.side) })));
</script>

<main>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if sub}
    <div class="row">
      {#if sub.feed.artwork_url}<img class="art" src={sub.feed.artwork_url} alt="" referrerpolicy="no-referrer" />{/if}
      <div class="grow">
        <h1>{sub.feed.title ?? sub.feed.url}</h1>
        <p class="muted">{sub.feed.author ?? ''}</p>
      </div>
    </div>
    <div class="row">
      <label><input type="checkbox" checked={sub.paused} onchange={() => patch({ paused: !sub!.paused })} /> Paused</label>
      <span class="spacer"></span>
      <button onclick={refresh} disabled={busy}>{busy ? 'Refreshing…' : 'Refresh'}</button>
      <button onclick={unsubscribe}>Unsubscribe</button>
    </div>
    {#if sub.feed.last_error}<p class="notice error">Last refresh: {sub.feed.last_error}</p>{/if}

    <form class="row dates" onsubmit={saveDates}>
      <label>
        New episodes start on <input type="date" bind:value={dates.pivot} />
        <span class="muted small">Empty: from the beginning</span>
      </label>
      <label>
        Nothing older than <input type="date" bind:value={dates.oldest} disabled={!dates.pivot} />
        <span class="muted small">Empty: no limit</span>
      </label>
      <button>Save</button>
    </form>

    {#each sections as { side, title, note, list } (side)}
      {#if list.length || side === 'new'}
        <h2>{title} <span class="muted small">{list.length} · {note}</span></h2>
        <ul class="episodes">
          {#each list as ep (ep.id)}
            <li class={{ dim: ep.side === 'too_old' || ep.is_video }}>
              <span class="grow">{ep.title}</span>
              <span class="muted small nowrap">{meta(ep)}</span>
            </li>
          {:else}
            <li class="muted">Nothing new yet.</li>
          {/each}
        </ul>
      {/if}
    {/each}
  {/if}
</main>
