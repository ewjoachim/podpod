<script lang="ts">
  import { api, duration, errorMessage, type Episode, type Subscription } from '../lib/api';
  import { navigate } from '../lib/router.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let order: 'oldest_first' | 'newest_first' | undefined = $state();
  let error: string | null = $state(null);
  let busy = $state(false);
  const path = () => ({ params: { path: { subscription_id: id } } });

  async function load(): Promise<void> {
    const [s, e] = await Promise.all([
      api.GET('/api/subscriptions'),
      api.GET('/api/subscriptions/{subscription_id}/episodes', {
        params: { path: { subscription_id: id }, query: order ? { order } : {} },
      }),
    ]);
    sub = s.data?.find((x) => x.id === id);
    episodes = e.data ?? [];
    error = e.error ? errorMessage(e.error) : null;
  }

  $effect(() => {
    load();
  });

  async function patch(body: { mode?: 'follow' | 'browse'; paused?: boolean }): Promise<void> {
    await api.PATCH('/api/subscriptions/{subscription_id}', { ...path(), body });
    await load();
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

  const date = (iso: string): string => new Date(iso).toLocaleDateString();
  const meta = (ep: Episode): string =>
    [date(ep.pub_date), duration(ep.duration_s), ep.is_video && 'video', ep.gone_from_feed && 'gone from feed']
      .filter(Boolean)
      .join(' · ');
  let effectiveOrder = $derived(order ?? sub?.sort_order ?? (sub?.mode === 'browse' ? 'newest_first' : 'oldest_first'));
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
      <label><input type="radio" checked={sub.mode === 'follow'} onchange={() => patch({ mode: 'follow' })} /> Follow</label>
      <label><input type="radio" checked={sub.mode === 'browse'} onchange={() => patch({ mode: 'browse' })} /> Browse</label>
      <label><input type="checkbox" checked={sub.paused} onchange={() => patch({ paused: !sub!.paused })} /> Paused</label>
      <span class="spacer"></span>
      <button onclick={refresh} disabled={busy}>{busy ? 'Refreshing…' : 'Refresh'}</button>
      <button onclick={unsubscribe}>Unsubscribe</button>
    </div>
    {#if sub.feed.last_error}<p class="notice error">Last refresh: {sub.feed.last_error}</p>{/if}

    <h2>
      Episodes
      <select class="small" value={effectiveOrder} onchange={(e) => { order = e.currentTarget.value as typeof order; load(); }}>
        <option value="oldest_first">Oldest first</option>
        <option value="newest_first">Newest first</option>
      </select>
    </h2>
    <ul class="episodes">
      {#each episodes as ep (ep.id)}
        <li class={{ dim: ep.before_listen_from || ep.is_video }}>
          <span class="grow">{ep.title}</span>
          <span class="muted small nowrap">{meta(ep)}</span>
        </li>
      {:else}
        <li class="muted">No episodes.</li>
      {/each}
    </ul>
    {#if sub.listen_from}
      <p class="muted small">Dimmed episodes predate {date(sub.listen_from)}, when you subscribed with “new episodes only”.</p>
    {/if}
  {/if}
</main>
