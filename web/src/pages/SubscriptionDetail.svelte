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
  import { restoreScroll } from '../lib/router.svelte';
  import { extraWide } from '../lib/screen';
  import SubscriptionSettings from './SubscriptionSettings.svelte';

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let error: string | null = $state(null);
  let marked: string[] = $state([]);
  /** One end of the episodes to mark, while choosing the other. */
  let end: Episode | null = $state(null);
  const path = () => ({ params: { path: { subscription_id: id } } });

  // The server lists what plays first at the top: the followed ones oldest first, then the backlog newest first.
  let following = $derived(episodes.filter((ep) => ep.side === 'new').reverse());
  let backlog = $derived(episodes.filter((ep) => ep.side === 'old'));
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

  function markFrom(ep: Episode): void {
    end = ep;
    marked = [];
  }

  /** Everything on the page between `end` and this episode, except the one playing. */
  function markTo(other: Episode): Promise<void> {
    const listed = [...following, ...backlog];
    // By id: the list may have been loaded again since the first tap.
    const ends = [end!, other].map(({ id }) => listed.findIndex((ep) => ep.id === id));
    end = null;
    const ids = listed
      .slice(Math.min(...ends), Math.max(...ends) + 1)
      .filter((ep) => ep.status === 'open' && ep.id !== player.episode?.episode_id)
      .map((ep) => ep.id);
    return markAll(ids, 'played');
  }

  function actions(ep: Episode): Action[] {
    const episode = fromEpisode(ep, sub!);
    const playNow = { label: 'Play now', run: () => play(episode) };
    const follow =
      ep.id === following.at(-1)?.id
        ? []
        : [{ label: 'Follow from here', run: () => patch({ pivot_at: ep.pub_date }).then(refresh) }];
    const { label, run } = playNextAction(episode, ep.status !== 'open');
    const playNext = ep.is_video || sub!.paused ? [] : [{ label, run: () => run().then(load) }];
    if (ep.status !== 'open') return [playNow, ...playNext, ...follow, { label: 'Put back', run: () => reopen(ep.id).then(load) }, goToDetails(episode)];
    return [
      playNow,
      ...playNext,
      ...follow,
      { label: 'Mark several as played', run: () => markFrom(ep) },
      { label: 'Mark as played', run: () => markPlayed(episode).then(load) },
      goToDetails(episode),
    ];
  }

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

{#snippet row(ep: Episode, first: boolean, last: boolean)}
  <EpisodeRow
    episode={fromEpisode(ep, sub!)}
    actions={actions(ep)}
    onpick={end ? () => markTo(ep) : undefined}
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
        <button class="link" onclick={() => markTo([...following, ...backlog].at(-1)!)}>All older</button>
        <button class="link" onclick={() => markTo([...following, ...backlog].at(0)!)}>All newer</button>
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

    {@render part(
      'Following',
      !following.length ? 'New episodes will appear here' : backlog.length ? 'Plays before the backlog, oldest first' : 'Oldest first',
      following,
    )}
    {#if backlog.length}{@render part('Backlog', 'Plays when you’re up to date, latest first', backlog)}{/if}
    {#if episodes.length > 20}
      <div class="jump">
        <button class="icon" aria-label="Go to the top" onclick={() => scrollTo(0, 0)}><Icon name="up" /></button>
        <button class="icon" aria-label="Go to the bottom" onclick={() => scrollTo(0, document.body.scrollHeight)}><Icon name="down" /></button>
      </div>
    {/if}
  {/if}
</main>

{#if sub && extraWide.current}<SubscriptionSettings {id} beside={sub} onchange={load} />{/if}
