<script lang="ts">
  import { duration, type StackItem } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import InstallNote from '../lib/InstallNote.svelte';
  import Link from '../lib/Link.svelte';
  import { goToDetails, goToPodcast, markPlayed, last, playNextAction, reopen } from '../lib/marks.svelte';
  import type { Action } from '../lib/MenuButton.svelte';
  import PlayerCard from '../lib/PlayerCard.svelte';
  import { left, play, refresh, upFirst } from '../lib/player.svelte';
  import { mouse, wide } from '../lib/screen';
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

  const actions = (item: StackItem): Action[] => [
    { label: 'Play now', run: () => play(item) },
    playNextAction(item),
    { label: 'Mark as played', run: () => markPlayed(item) },
    // With a mouse, the titles are links instead.
    ...(mouse.current ? [] : [goToDetails(item), goToPodcast(item)]),
  ];
  const progress = (item: StackItem): string =>
    [item.section === 'next' && 'Play next', item.position_s > 0 && `${duration(Math.max(60, left(item)))} left`]
      .filter(Boolean)
      .join(' · ');
</script>

<main>
  <h1>Up next</h1>
  <InstallNote />
  {#if last.played}
    <p class="notice row">
      <span class="grow">Marked as played: {last.played.title}</span>
      <button class="link" onclick={() => reopen(last.played!.episode_id)}>Undo</button>
    </p>
  {/if}
  {#if first && !wide.current}<PlayerCard episode={first} />{/if}

  {#if following.length}
    <div class="row heading">
      <h2 class="grow">Then</h2>
      {#if backlog.length || stack.total === stack.items.length}
        <span class="muted">{duration(newTime)} of content</span>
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
            inline={mouse.current}
            hue={hue(item.subscription_id)}
            time={duration(startsIn)}
            note={progress(item)}
            first={i === 0}
            last={i === stops.length - 1}
          />
        {/each}
      </ul>
    {/each}
  {/if}

  {#if backlog.length}
    <h3>Backlog</h3>
    <ul class="line episodes timed">
      {#each backlog as { item, startsIn }, i (item.episode_id)}
        <EpisodeRow
          episode={item}
          actions={actions(item)}
          inline={mouse.current}
          hue={hue(item.subscription_id)}
          time={duration(startsIn)}
          note={[item.show_title, progress(item)].filter(Boolean).join(' · ')}
          first={i === 0}
          last={i === backlog.length - 1}
        />
      {/each}
    </ul>
  {/if}
  {#if stack.total > stack.items.length}
    <p class="muted small">{stack.total - stack.items.length} more</p>
  {:else if stack.loaded && !stack.total}
    <p class="muted">Nothing left. <Link href="/subscriptions">Add a podcast</Link></p>
  {/if}
</main>
