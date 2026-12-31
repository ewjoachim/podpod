<script lang="ts">
  import { tick } from 'svelte';
  import { api, day, duration, errorMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { goToDetails, markPlayed, playNextAction, reopen } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import { recordAll } from '../lib/outbox';
  import { fromEpisode, play, player, refresh } from '../lib/player.svelte';
  import { podcastPath } from '../lib/podcasts';
  import { restoreScroll } from '../lib/router.svelte';
  import { extraWide } from '../lib/screen';
  import SubscriptionSettings from './SubscriptionSettings.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let error: string | null = $state(null);
  let marked: string[] = $state([]);
  /** One end of a range of episodes, while choosing the other. */
  let end: Episode | null = $state(null);
  let making: 'played' | 'series' = $state('played');
  const path = () => ({ params: { path: { subscription_id: id } } });

  /** Only how this page shows them: what plays first doesn't change. */
  let oldestFirst = $state(false);
  // The server lists what plays first at the top: the followed ones oldest first, then the backlog newest first.
  let toFollow = $derived(episodes.filter((ep) => ep.side === 'new'));
  let following = $derived(oldestFirst ? toFollow : [...toFollow].reverse());
  let backlog = $derived.by(() => {
    const newestFirst = episodes.filter((ep) => ep.side === 'old');
    return oldestFirst ? newestFirst.sort(byDate) : newestFirst;
  });
  let listed = $derived(oldestFirst ? [...backlog, ...following] : [...following, ...backlog]);
  let waiting = $derived(episodes.filter((ep) => ep.status === 'open' && !ep.left_out));

  async function load(): Promise<void> {
    const [s, e] = await Promise.all([
      api.GET('/api/subscriptions'),
      api.GET('/api/subscriptions/{subscription_id}/episodes', path()),
    ]);
    sub = s.data?.find((x) => x.id === id);
    episodes = e.data ?? [];
    error = e.error ? errorMessage(e.error) : null;
    await tick();
    restoreScroll();
  }

  $effect(() => {
    load();
  });

  async function patch(body: SubscriptionPatch): Promise<void> {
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

  function choose(ep: Episode, purpose: typeof making): void {
    end = ep;
    making = purpose;
    marked = [];
  }

  /** Everything on the page between `end` and this episode. */
  function chooseTo(other: Episode): Promise<void> {
    // By id: the list may have been loaded again since the first tap.
    const ends = [end!, other].map(({ id }) => listed.findIndex((ep) => ep.id === id));
    end = null;
    const between = listed.slice(Math.min(...ends), Math.max(...ends) + 1);
    if (making === 'series') return setSeries(between.filter((ep) => !ep.is_video && !ep.left_out), true);
    const ids = between
      .filter((ep) => ep.status === 'open' && ep.id !== player.episode?.episode_id)
      .map((ep) => ep.id);
    return markAll(ids, 'played');
  }

  async function setSeries(parts: Episode[], together: boolean): Promise<void> {
    if (together && parts.length < 2) return;
    try {
      const body = { episode_ids: parts.map((ep) => ep.id), together };
      const { error: failed } = await api.PUT('/api/subscriptions/{subscription_id}/series', { ...path(), body });
      await Promise.all([load(), refresh()]);
      if (failed) error = errorMessage(failed);
    } catch {
      error = 'No connection.';
    }
  }

  function actions(ep: Episode): Action[] {
    const episode = fromEpisode(ep, sub!);
    const playNow = { label: 'Play now', run: () => play(episode) };
    const follow =
      ep.id === toFollow[0]?.id
        ? []
        : [{ label: 'Follow from here', run: () => patch({ pivot_at: ep.pub_date }).then(refresh) }];
    const { label, run } = playNextAction(episode, ep.status !== 'open');
    const playNext = ep.is_video || sub!.paused ? [] : [{ label, run: () => run().then(load) }];
    const series = [
      ...(ep.is_video || ep.left_out ? [] : [{ label: 'Make a series', run: () => choose(ep, 'series') }]),
      ...(ep.series ? [{ label: 'Not a series', run: () => setSeries(episodes.filter((e) => e.series === ep.series), false) }] : []),
    ];
    if (ep.status !== 'open') {
      return [playNow, ...playNext, ...follow, { label: 'Put back', run: () => reopen(ep.id).then(load) }, ...series, goToDetails(episode)];
    }
    return [
      playNow,
      ...playNext,
      ...follow,
      { label: 'Mark several as played', run: () => choose(ep, 'played') },
      { label: 'Mark as played', run: () => markPlayed(episode).then(load) },
      ...series,
      goToDetails(episode),
    ];
  }

  const byDate = (a: Episode, b: Episode): number =>
    Date.parse(a.pub_date) - Date.parse(b.pub_date) || (a.part_index ?? 0) - (b.part_index ?? 0);

  function partOf({ part_index, part_total }: Episode): string | undefined {
    if (!part_index) return undefined;
    return part_total ? `${part_index}/${part_total}` : `Part ${part_index}`;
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

{#snippet part(title: string, about: string, list: Episode[])}
  <div class="row heading">
    <h2 class="grow">{title}</h2>
    <span class="muted small">{list.filter((ep) => waiting.includes(ep)).length} to play</span>
  </div>
  <p class="muted small about">{about}</p>
  <ul class="line episodes">
    {#each list as ep, i (ep.id)}{@render row(ep, i === 0, i === list.length - 1)}{/each}
  </ul>
{/snippet}

{#snippet backlogPart()}
  {#if backlog.length}{@render part('Backlog', 'Plays when you’re up to date, latest first', backlog)}{/if}
{/snippet}

{#snippet row(ep: Episode, first: boolean, last: boolean)}
  <EpisodeRow
    episode={fromEpisode(ep, sub!)}
    actions={actions(ep)}
    onpick={end ? () => chooseTo(ep) : undefined}
    picked={end?.id === ep.id}
    hue={hue(id)}
    note={note(ep)}
    dim={ep.is_video || ep.left_out || ep.status !== 'open'}
    pill={ep.status !== 'open' ? 'Played' : ep.left_out ? 'Filtered out' : partOf(ep)}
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
        <h1><Link href={podcastPath(sub.feed.url, sub.feed.title ?? '')}>{sub.feed.title ?? sub.feed.url}</Link></h1>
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
        {#if making === 'series'}
          <span>Now tap the other end of the series</span>
        {:else}
          <span>Now tap the last one</span>
          <button class="link" onclick={() => chooseTo(listed.at(oldestFirst ? 0 : -1)!)}>All older</button>
          <button class="link" onclick={() => chooseTo(listed.at(oldestFirst ? -1 : 0)!)}>All newer</button>
        {/if}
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

    {#if episodes.length > 1}
      <button class="link order" onclick={() => (oldestFirst = !oldestFirst)}>Show {oldestFirst ? 'newest' : 'oldest'} first</button>
    {/if}
    {#if oldestFirst}{@render backlogPart()}{/if}
    {@render part(
      'Following',
      !following.length ? 'New episodes will appear here' : backlog.length ? 'Plays before the backlog, oldest first' : 'Plays oldest first',
      following,
    )}
    {#if !oldestFirst}{@render backlogPart()}{/if}
  {/if}
</main>

{#if sub && extraWide.current}<SubscriptionSettings {id} beside={sub} onchange={load} />{/if}
