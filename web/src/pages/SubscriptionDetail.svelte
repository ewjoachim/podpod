<script lang="ts">
  import { tick } from 'svelte';
  import { api, day, duration, errorMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { dismiss, playNextAction, reopen } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import { recordAll } from '../lib/outbox';
  import PivotPicker from '../lib/PivotPicker.svelte';
  import { fromEpisode, play, player, refresh } from '../lib/player.svelte';
  import { extraWide } from '../lib/screen';
  import SubscriptionSettings from './SubscriptionSettings.svelte';

  const OLDER_SHOWN = 2;

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let error: string | null = $state(null);
  let expanded = $state(false);
  let moving = $state(false);
  let marked: string[] = $state([]);
  /** One end of the episodes to mark, while choosing the other. */
  let end: Episode | null = $state(null);
  const path = () => ({ params: { path: { subscription_id: id } } });

  // The server lists what plays first at the top: new ones oldest first, then the others newest first.
  let open = $derived(episodes.filter((ep) => ep.status === 'open'));
  let newer = $derived(open.filter((ep) => ep.side === 'new'));
  let older = $derived(open.filter((ep) => ep.side === 'old').reverse());
  let leftOut = $derived(open.filter((ep) => ep.side === 'too_old').reverse());
  let done = $derived(episodes.filter((ep) => ep.status !== 'open'));
  let above = $derived(expanded ? [...leftOut, ...older] : older.slice(-OLDER_SHOWN));
  let hidden = $derived(leftOut.length + older.length - above.length);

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

  /** The rows appear above what's on screen, which mustn't move. */
  async function expand(): Promise<void> {
    const before = document.documentElement.scrollHeight;
    expanded = true;
    await tick();
    scrollBy(0, document.documentElement.scrollHeight - before);
  }

  async function markAll(ids: string[], status: 'played' | 'open'): Promise<void> {
    marked = status === 'played' ? ids : [];
    episodes = episodes.map((ep) => (ids.includes(ep.id) ? { ...ep, status } : ep));
    await recordAll(ids, { status });
    await Promise.all([load(), refresh()]);
  }

  async function markFrom(ep: Episode): Promise<void> {
    end = ep;
    marked = [];
    if (hidden) await expand();
  }

  /** Everything between the two, except the episode playing. Without `other`, up to the latest. */
  function markTo(other?: Episode): Promise<void> {
    const a = Date.parse(end!.pub_date);
    const b = other ? Date.parse(other.pub_date) : Infinity;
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
    const limit = { label: 'Hide older episodes than this', run: () => patch({ oldest_at: ep.pub_date }) };
    const playNext = playNextAction({ ...episode, subscription_id: id });
    return [
      playNow,
      ...(ep.is_video || sub!.paused ? [] : [playNext]),
      { label: 'Mark several as played', run: () => markFrom(ep) },
      ...(ep.side === 'new' ? [] : [limit]),
      { label: 'Dismiss', run: () => dismiss(episode).then(load) },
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
      ep.status === 'dismissed' && 'dismissed',
    ]
      .filter(Boolean)
      .join(' · ');
  }
</script>

{#snippet row(ep: Episode, last = false)}
  <EpisodeRow
    episode={fromEpisode(ep, sub!)}
    actions={actions(ep)}
    onpick={end ? () => markTo(ep) : undefined}
    picked={end?.id === ep.id}
    hue={hue(id)}
    note={note(ep)}
    dashed={ep.side !== 'new'}
    dim={ep.side === 'too_old' || ep.is_video}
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
        <span class="grow">Now tap the last one</span>
        <button class="link" onclick={() => markTo()}>All newer</button>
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

    {#if hidden}
      <button class="link indent" onclick={expand}>{hidden} more</button>
    {/if}
    {#if expanded && leftOut.length && sub.oldest_at}
      <p class="muted small indent">{leftOut.length} hidden, before {day(sub.oldest_at)}</p>
    {/if}
    {#if older.length}<p class="muted small indent">{older.length} older ↑</p>{/if}
    <ul class="line episodes">
      {#each above as ep (ep.id)}{@render row(ep)}{/each}
    </ul>
    <div class={['pivot', 'row', hue(id), { top: !older.length }]}>
      <span class="grow">{sub.pivot_at ? `New since ${day(sub.pivot_at)}` : 'From the beginning'}</span>
      <button class="link" onclick={() => (moving = true)}>Move</button>
    </div>
    <p class={['muted small indent', newer.length && 'on-line', hue(id)]}>{newer.length ? `${newer.length} new ↓` : 'Nothing new'}</p>
    <ul class="line episodes">
      {#each newer as ep, i (ep.id)}{@render row(ep, i === newer.length - 1)}{/each}
    </ul>

    {#if done.length && !end}
      <details>
        <summary>Done <span class="muted small">{done.length}</span></summary>
        <ul class="line episodes">
          {#each done as ep, i (ep.id)}{@render row(ep, i === done.length - 1)}{/each}
        </ul>
      </details>
    {/if}
  {/if}
</main>

{#if sub && extraWide.current}<SubscriptionSettings {id} beside={sub} onchange={load} />{/if}

{#if moving && sub}
  <PivotPicker
    episodes={[...leftOut, ...older, ...newer]}
    pivot={sub.pivot_at}
    hue={hue(id)}
    onsave={(pivot_at) => patch({ pivot_at })}
    oncancel={() => (moving = false)}
  />
{/if}
