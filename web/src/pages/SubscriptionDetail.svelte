<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { tick } from 'svelte';
  import { api, day, duration, errorMessage, serverMessage, type Episode, type Subscription, type SubscriptionPatch } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { goToDetails, markPlayed, playNextAction, reopen } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import { recordAll } from '../lib/outbox';
  import { fromEpisode, play, player, refresh } from '../lib/player.svelte';
  import { creatorPath, podcastPath } from '../lib/podcasts';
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
  let oldestFirst = $state({ new: false, old: false });
  // The server lists what plays first at the top: the followed ones oldest first, then the backlog newest first.
  let toFollow = $derived(episodes.filter((ep) => ep.side === 'new'));
  let following = $derived(oldestFirst.new ? toFollow : [...toFollow].reverse());
  let newestBacklog = $derived(episodes.filter((ep) => ep.side === 'old'));
  let backlog = $derived(oldestFirst.old ? [...newestBacklog].sort(byDate) : newestBacklog);
  let listed = $derived([...following, ...backlog]);
  let byAge = $derived([...(oldestFirst.old ? backlog : [...backlog].reverse()), ...toFollow]);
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
      error = m.no_connection();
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

  /** Everything between `end` and this episode, in the order of the page or of another list. */
  function chooseTo(other: Episode, list = listed): Promise<void> {
    // By id: the list may have been loaded again since the first tap.
    const ends = [end!, other].map(({ id }) => list.findIndex((ep) => ep.id === id));
    end = null;
    const between = list.slice(Math.min(...ends), Math.max(...ends) + 1);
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
      error = m.no_connection();
    }
  }

  function actions(ep: Episode): Action[] {
    const episode = fromEpisode(ep, sub!);
    const playNow = { label: m.play_now(), run: () => play(episode) };
    const follow =
      ep.id === toFollow[0]?.id
        ? []
        : [{ label: m.follow_from_here(), run: () => patch({ pivot_at: ep.pub_date }).then(refresh) }];
    const { label, run } = playNextAction(episode);
    const playNext = ep.is_video || sub!.paused ? [] : [{ label, run: () => run().then(load) }];
    const series = [
      ...(ep.is_video || ep.left_out ? [] : [{ label: m.make_series(), run: () => choose(ep, 'series') }]),
      ...(ep.series ? [{ label: m.not_series(), run: () => setSeries(episodes.filter((e) => e.series === ep.series), false) }] : []),
    ];
    if (ep.status !== 'open') {
      return [playNow, ...playNext, ...follow, { label: m.put_back(), run: () => reopen(ep.id).then(load) }, ...series, goToDetails(episode)];
    }
    return [
      playNow,
      ...playNext,
      ...follow,
      { label: m.mark_several(), run: () => choose(ep, 'played') },
      { label: m.mark_as_played(), run: () => markPlayed(episode).then(load) },
      ...series,
      goToDetails(episode),
    ];
  }

  function byDate(a: Episode, b: Episode): number {
    return Date.parse(a.pub_date) - Date.parse(b.pub_date) || (a.part_index ?? 0) - (b.part_index ?? 0);
  }

  function partOf({ part_index, part_total }: Episode): string | undefined {
    if (!part_index) return undefined;
    return part_total ? `${part_index}/${part_total}` : m.part({ number: part_index });
  }

  function note(ep: Episode): string {
    const position = player.episode?.episode_id === ep.id ? player.position : ep.position_s;
    const remaining = ep.duration_s && position > 0 && ep.status === 'open' ? Math.max(60, ep.duration_s - position) : null;
    return [
      day(ep.pub_date),
      remaining ? m.time_left({ time: duration(remaining) }) : duration(ep.duration_s),
      ep.is_video && m.video(),
      ep.gone_from_feed && m.gone(),
    ]
      .filter(Boolean)
      .join(' · ');
  }
</script>

{#snippet part(title: string, about: string, list: Episode[], side: 'new' | 'old')}
  {const count = $derived(list.filter((ep) => waiting.includes(ep)).length)}
  <section class="part">
    <div class="row heading">
      <h2 class="grow">{title}</h2>
      <span class="muted small">{m.to_play({ count })}</span>
      {#if count && list.length > 1}
        {const label = $derived(oldestFirst[side] ? m.newest_first() : m.oldest_first())}
        <button class="icon order" aria-label={label} title={label} onclick={() => (oldestFirst[side] = !oldestFirst[side])}>
          <Icon name={oldestFirst[side] ? 'up' : 'down'} size={18} />
        </button>
      {/if}
    </div>
    <p class="muted small about">{about}</p>
    <ul class="line episodes">
      {#each list as ep, i (ep.id)}{@render row(ep, i === 0, i === list.length - 1)}{/each}
    </ul>
  </section>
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
    pill={ep.status !== 'open' ? m.played() : ep.left_out ? m.filtered_out() : partOf(ep)}
    {first}
    {last}
  />
{/snippet}

<main>
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if sub}
    <header class="row show">
      <Link href="/subscriptions" class="icon" label={m.back()}><Icon name="back" size={24} /></Link>
      <Artwork url={sub.feed.artwork_url} size={64} />
      <div class="grow">
        <h1><Link href={podcastPath(sub.feed.url, sub.feed.title ?? '')}>{sub.feed.title ?? sub.feed.url}</Link></h1>
        {#if sub.feed.author}
          <Link href={creatorPath(sub.feed.author, sub.feed.url)} class="link small">{sub.feed.author}</Link>
        {/if}
        <p class="muted small">
          {[
            sub.paused && m.paused(),
            sub.speed && `${sub.speed}×`,
            sub.trim_start_s && m.skips_start({ seconds: sub.trim_start_s }),
            sub.trim_end_s && m.skips_end({ seconds: sub.trim_end_s }),
          ]
            .filter(Boolean)
            .join(' · ')}
        </p>
      </div>
      {#if !extraWide.current}
        <Link href="/subscriptions/{id}/settings" class="icon" label={m.settings()}><Icon name="settings" size={24} /></Link>
      {/if}
    </header>
    {#if sub.feed.description}
      <div class="excerpt small">
        <p class="muted">{sub.feed.description}</p>
        <Link href={podcastPath(sub.feed.url, sub.feed.title ?? '')} class="link">{m.show_more()}</Link>
      </div>
    {/if}
    {#if end}
      <div class="notice row sticky" role="status">
        {#if making === 'series'}
          <span>{m.tap_series_end()}</span>
        {:else}
          <span>{m.tap_last()}</span>
          <button class="link" onclick={() => chooseTo(byAge[0]!, byAge)}>{m.all_older()}</button>
          <button class="link" onclick={() => chooseTo(byAge.at(-1)!, byAge)}>{m.all_newer()}</button>
        {/if}
        <button class="link" onclick={() => (end = null)}>{m.cancel()}</button>
      </div>
    {/if}
    {#if marked.length}
      <p class="notice row">
        <span class="grow">{m.count_marked({ count: marked.length })}</span>
        <button class="link" onclick={() => markAll(marked, 'open')}>{m.undo()}</button>
      </p>
    {/if}
    {#if sub.feed.last_error}<p class="notice error">{m.last_refresh({ error: serverMessage(sub.feed.last_error) })}</p>{/if}

    {@render part(
      m.following(),
      !following.length ? m.about_following_empty() : backlog.length ? m.about_following() : m.about_following_only(),
      following,
      'new',
    )}
    {#if backlog.length}{@render part(m.backlog(), m.about_backlog(), backlog, 'old')}{/if}
  {/if}
</main>

{#if sub && extraWide.current}<SubscriptionSettings {id} beside={sub} onchange={load} />{/if}
