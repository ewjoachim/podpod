<script lang="ts">
  import { api, errorMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import { fromEpisode } from '../lib/player.svelte';
  import { navigate } from '../lib/router.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let form = $state({ pivot: '', oldest: '', trimStart: 0, trimEnd: 0, speed: 1 });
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
    form = {
      pivot: toInput(sub?.pivot_at),
      oldest: toInput(sub?.oldest_at),
      trimStart: sub?.trim_start_s ?? 0,
      trimEnd: sub?.trim_end_s ?? 0,
      speed: sub?.speed ?? 1,
    };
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
  async function saveSettings(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const body: SubscriptionPatch = {
      trim_start_s: form.trimStart || 0,
      trim_end_s: form.trimEnd || 0,
      speed: form.speed === 1 ? null : form.speed,
    };
    if (form.pivot !== toInput(sub?.pivot_at)) body.pivot_at = fromInput(form.pivot);
    if (form.oldest !== toInput(sub?.oldest_at)) body.oldest_at = fromInput(form.oldest);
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
  const note = (ep: Episode): string => (ep.is_video ? 'video' : ep.gone_from_feed ? 'gone from feed' : '');
  const isDone = (ep: Episode): boolean => ep.status !== 'open';
  const bySide = (side: Episode['side']): Episode[] => episodes.filter((ep) => ep.side === side && !isDone(ep));
  let sections = $derived([
    { title: 'New', note: 'Oldest first.', list: bySide('new') },
    { title: 'Older', note: 'Newest first, when no podcast has anything new.', list: bySide('old') },
    { title: 'Left out', note: 'Older than your limit.', list: bySide('too_old'), dim: true },
    { title: 'Played', note: '', list: episodes.filter((ep) => ep.status === 'played' || ep.status === 'completed') },
    { title: 'Dismissed', note: '', list: episodes.filter((ep) => ep.status === 'dismissed') },
  ]);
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

    <form class="row dates" onsubmit={saveSettings}>
      <label>
        New episodes start on <input type="date" bind:value={form.pivot} />
        <span class="muted small">Empty: from the beginning</span>
      </label>
      <label>
        Nothing older than <input type="date" bind:value={form.oldest} disabled={!form.pivot} />
        <span class="muted small">Empty: no limit</span>
      </label>
      <label>
        Skip at the start <input type="number" min="0" max="600" bind:value={form.trimStart} />
        <span class="muted small">Seconds</span>
      </label>
      <label>
        Skip at the end <input type="number" min="0" max="600" bind:value={form.trimEnd} />
        <span class="muted small">Seconds</span>
      </label>
      <label>
        Speed
        <select bind:value={form.speed}>
          {#each [0.8, 1, 1.1, 1.2, 1.3, 1.5, 1.75, 2] as speed (speed)}<option value={speed}>{speed}×</option>{/each}
        </select>
      </label>
      <button>Save</button>
    </form>

    {#each sections as { title, note: explanation, list, dim } (title)}
      {#if list.length || title === 'New'}
        <h2>{title} <span class="muted small">{[list.length, explanation].filter(Boolean).join(' · ')}</span></h2>
        <ul class="episodes">
          {#each list as ep (ep.id)}
            <EpisodeRow
              episode={fromEpisode(ep, sub)}
              done={isDone(ep)}
              dim={dim || ep.is_video}
              note={note(ep)}
              onmark={load}
            />
          {:else}
            <li class="muted">Nothing new.</li>
          {/each}
        </ul>
      {/if}
    {/each}
  {/if}
</main>
