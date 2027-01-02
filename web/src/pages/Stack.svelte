<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { day, duration, type StackItem } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import InstallNote from '../lib/InstallNote.svelte';
  import Link from '../lib/Link.svelte';
  import { goToDetails, goToPodcast, markPlayed, playNextAction } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import PlayedNotice from '../lib/PlayedNotice.svelte';
  import { current, left, play, refresh, upFirst, type Playable } from '../lib/player.svelte';
  import { stack } from '../lib/stack.svelte';

  type Stop = { item: StackItem; startsIn: number };

  let first = $derived(upFirst());
  let stops = $derived.by(() => {
    let startsIn = first ? left(first) : 0;
    return stack.items
      .filter((item) => item.episode_id !== first?.episode_id)
      .map((item): Stop => {
        const stop = { item, startsIn };
        startsIn += left(item);
        return stop;
      });
  });
  let following = $derived(stops.filter((s) => s.item.section !== 'old'));
  let backlog = $derived(stops.filter((s) => s.item.section === 'old'));
  let newTime = $derived(following.reduce((sum, s) => sum + left(s.item), 0));

  /** One group for each run of episodes of the same show. */
  let groups = $derived(
    following.reduce<{ show: StackItem; stops: Stop[] }[]>((all, stop) => {
      const group = all.at(-1);
      const same =
        group?.show.subscription_id === stop.item.subscription_id &&
        (group.show.section === 'next') === (stop.item.section === 'next');
      if (same) group.stops.push(stop);
      else all.push({ show: stop.item, stops: [stop] });
      return all;
    }, []),
  );

  $effect(() => {
    void refresh();
    const onvisible = () => document.visibilityState === 'visible' && void refresh();
    document.addEventListener('visibilitychange', onvisible);
    return () => document.removeEventListener('visibilitychange', onvisible);
  });

  const actions = (item: Playable): Action[] => [
    { label: m.play_now(), run: () => play(item) },
    ...(item.episode_id === first?.episode_id ? [] : [playNextAction(item)]),
    { label: m.mark_as_played(), run: () => markPlayed(item) },
    goToDetails(item),
    goToPodcast(item),
  ];
  /** The time it takes, or what's left of it. */
  const length = (item: Playable): string => {
    if (!item.duration_s) return '';
    const time = duration(Math.max(60, left(item)));
    return current(item).position > 0 ? m.time_left({ time }) : time;
  };
  const about = (item: Playable & { section?: StackItem['section'] }, month?: 'short'): string =>
    [item.section === 'next' && m.play_next(), length(item), day(item.pub_date, month)].filter(Boolean).join(' · ');
</script>

<main>
  <h1>{m.listen()}</h1>
  <InstallNote />
  <PlayedNotice />
  {#if first}
    <ul class="line episodes timed">
      <EpisodeRow
        episode={first}
        actions={actions(first)}
        hue={hue(first.subscription_id)}
        time=""
        artwork={first.artwork_url}
        above={first.show_title ?? ''}
        note={about(first, 'short')}
        first
        last
      />
    </ul>
  {/if}

  {#if following.length}
    <section class="part">
      <div class="row heading">
        <h2 class="grow">{m.then()}</h2>
        {#if backlog.length || stack.total === stack.items.length}
          <span class="muted">{m.of_content({ time: duration(newTime) })}</span>
        {/if}
      </div>
      {#each groups as { show, stops } (show.episode_id)}
        <h3 class={hue(show.subscription_id)}>
          <Link href="/subscriptions/{show.subscription_id}"><Artwork url={show.artwork_url} size={30} />{show.show_title}</Link>
        </h3>
        <ul class="line episodes timed">
          {#each stops as { item, startsIn }, i (item.episode_id)}
            <EpisodeRow
              episode={item}
              actions={actions(item)}
              hue={hue(item.subscription_id)}
              time={duration(startsIn)}
              note={about(item)}
              first={i === 0}
              last={i === stops.length - 1}
            />
          {/each}
        </ul>
      {/each}
    </section>
  {/if}

  {#if backlog.length}
    <section class="part">
      <div class="row heading"><h2>{m.backlog()}</h2></div>
      <ul class="line episodes timed">
        {#each backlog as { item, startsIn }, i (item.episode_id)}
          <EpisodeRow
            episode={item}
            actions={actions(item)}
            hue={hue(item.subscription_id)}
            time={duration(startsIn)}
            artwork={item.artwork_url}
            above={item.show_title ?? ''}
            note={about(item, 'short')}
            first={i === 0}
            last={i === backlog.length - 1}
          />
        {/each}
      </ul>
    </section>
  {/if}
  {#if stack.total > stack.items.length}
    <p class="muted small">{m.more_count({ count: stack.total - stack.items.length })}</p>
  {:else if stack.loaded && !stack.total}
    <p class="muted">{m.nothing_left()} <Link href="/subscriptions">{m.add_a_podcast()}</Link></p>
  {/if}
</main>
