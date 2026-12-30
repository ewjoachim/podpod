<script lang="ts">
  import { api, day, duration, errorMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { markPlayed, playNextAction, reopen } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import { recordAll } from '../lib/outbox';
  import PivotPicker from '../lib/PivotPicker.svelte';
  import { fromEpisode, play, player, refresh } from '../lib/player.svelte';
  import { extraWide } from '../lib/screen';
  import SubscriptionSettings from './SubscriptionSettings.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let error: string | null = $state(null);
  let moving = $state(false);
  let marked: string[] = $state([]);
  /** One end of the episodes to mark, while choosing the other. */
  let end: Episode | null = $state(null);
  const path = () => ({ params: { path: { subscription_id: id } } });

  let open = $derived(episodes.filter((ep) => ep.status === 'open'));
  // The server lists what plays first at the top: new ones oldest first, then the others newest first.
  let newer = $derived(episodes.filter((ep) => ep.side === 'new').reverse());
  let older = $derived(episodes.filter((ep) => ep.side === 'old'));
  let waiting = $derived(open.filter((ep) => !ep.left_out));
  let openNewer = $derived(waiting.filter((ep) => ep.side === 'new').length);
  let openOlder = $derived(waiting.length - openNewer);

  async function load(): Promise<void> {
    const [s, e] = await Promise.all([
      api.GET('/api/subscriptions'),
      api.GET('/api/subscriptions/{subscription_id}/episodes', path()),
    ]);
    sub = s.data?.find((x) => x.id === id);
    episodes = e.data ?? [];
    error = e.error ? errorMessage(e.error) : null;
  }

  $effect(() => {
    load();
  });

  async function patch(body: SubscriptionPatch): Promise<void> {
    moving = false;
    try {
      await api.PATCH('/api/subscriptions/{subscription_id}', { ...path(), body });
      await load();
    } catch {
      error = "No connection.";
    }
  }

  async function markAll(ids: string[], status: 'played' | 'open'): Promise<void> {
    marked = status === 'played' ? ids : [];
    episodes = episodes.map((ep) => (ids.includes(ep.id) ? { ...ep, status } : ep));
    await recordAll(ids, { status });
    await Promise.all([load(), refresh()]);
  }

  function markFrom(ep: Episode): void {
    end = ep;
    marked = [];
  }

  /** Everything between `end` and this date, except the episode playing. */
  function markTo(b: number): Promise<void> {
    const a = Date.parse(end!.pub_date);
    const between = ({ pub_date }: Episode) =>
      Date.parse(pub_date) >= Math.min(a, b) && Date.parse(pub_date) <= Math.max(a, b);
    end = null;
    const ids = open.filter((ep) => between(ep) && ep.id !== player.episode?.episode_id).map((ep) => ep.id);
    return markAll(ids, 'played');
  }

  function actions(ep: Episode): Action[] {
    const episode = fromEpisode(ep, sub!);
    const playNow = { label: 'Play now', run: () => play(episode) };
    if (ep.status !== 'open') return [playNow, { label: 'Put back', run: () => reopen(ep.id).then(load) }];
    const playNext = playNextAction({ ...episode, subscription_id: id });
    return [
      playNow,
      ...(ep.is_video || sub!.paused ? [] : [playNext]),
      { label: 'Mark several as played', run: () => markFrom(ep) },
      { label: 'Mark as played', run: () => markPlayed(episode).then(load) },
    ];
  }

  function note(ep: Episode): string {
    const position = player.episode?.episode_id === ep.id ? player.position : ep.position_s;
    const remaining = ep.duration_s && position > 0 && ep.status === 'open' ? Math.max(60, ep.duration_s - position) : null;
    return [
      day(ep.pub_date),
      remaining ? `${duration(remaining)} left` : duration(ep.duration_s),
      ep.is_video && 'video',
      ep.gone_from_feed && 'gone from feed',
    ]
      .filter(Boolean)
      .join(' · ');
  }
</script>

{#snippet row(ep: Episode, first: boolean, last: boolean)}
  <EpisodeRow
    episode={fromEpisode(ep, sub!)}
    actions={actions(ep)}
    onpick={end ? () => markTo(Date.parse(ep.pub_date)) : undefined}
    picked={end?.id === ep.id}
    hue={hue(id)}
    note={note(ep)}
    dashed={ep.side !== 'new'}
    dim={ep.is_video || ep.left_out || ep.status !== 'open'}
    pill={ep.status !== 'open' ? 'Played' : ep.left_out ? 'Filtered out' : undefined}
    {first}
    {last}
  />
{/snippet}

<main>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if sub}
    <header class="row show">
      <Link href="/subscriptions" class="icon" label="Back"><Icon name="back" size={24} /></Link>
      <Artwork url={sub.feed.artwork_url} size={64} />
      <div class="grow">
        <h1>{sub.feed.title ?? sub.feed.url}</h1>
        <p class="muted small">
          {[
            sub.paused && 'Paused',
            sub.speed && `${sub.speed}×`,
            sub.trim_start_s && `skips ${sub.trim_start_s}s at the start`,
            sub.trim_end_s && `${sub.trim_start_s ? '' : 'skips '}${sub.trim_end_s}s at the end`,
          ]
            .filter(Boolean)
            .join(' · ') || (sub.feed.author ?? '')}
        </p>
      </div>
      {#if !extraWide.current}
        <Link href="/subscriptions/{id}/settings" class="icon" label="Settings"><Icon name="settings" size={24} /></Link>
      {/if}
    </header>
    {#if end}
      <div class="notice row sticky" role="status">
        <span>Now tap the last one</span>
        <button class="link" onclick={() => markTo(-Infinity)}>All older</button>
        <button class="link" onclick={() => markTo(Infinity)}>All newer</button>
        <button class="link" onclick={() => (end = null)}>Cancel</button>
      </div>
    {/if}
    {#if marked.length}
      <p class="notice row">
        <span class="grow">{marked.length} {marked.length === 1 ? 'episode' : 'episodes'} marked as played</span>
        <button class="link" onclick={() => markAll(marked, 'open')}>Undo</button>
      </p>
    {/if}
    {#if sub.feed.last_error}<p class="notice error">Last refresh: {sub.feed.last_error}</p>{/if}

    <div class={['pivot', 'row', hue(id)]}>
      <span class="grow">
        {sub.pivot_at ? `New since ${day(sub.pivot_at)}` : 'From the beginning'}<br />
        <span class="muted small">{openNewer} new{openOlder ? ` · ${openOlder} older` : ''}</span>
      </span>
      <button class="link" onclick={() => (moving = true)}>Move</button>
    </div>
    <ul class="line episodes">
      {#each newer as ep, i (ep.id)}{@render row(ep, i === 0, !older.length && i === newer.length - 1)}{/each}
    </ul>
    {#if older.length}
      <p class={['muted small indent', newer.length && 'on-line', hue(id)]}>Older</p>
      <ul class="line episodes">
        {#each older as ep, i (ep.id)}{@render row(ep, !newer.length && i === 0, i === older.length - 1)}{/each}
      </ul>
    {/if}
  {/if}
</main>

{#if sub && extraWide.current}<SubscriptionSettings {id} beside={sub} onchange={load} />{/if}

{#if moving && sub}
  <PivotPicker
    episodes={[...newer, ...older].filter((ep) => waiting.includes(ep))}
    pivot={sub.pivot_at}
    hue={hue(id)}
    onsave={(pivot_at) => patch({ pivot_at })}
    oncancel={() => (moving = false)}
  />
{/if}
