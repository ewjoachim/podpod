<script lang="ts">
  import EpisodeRow from '../lib/EpisodeRow.svelte';
  import InstallNote from '../lib/InstallNote.svelte';
  import Link from '../lib/Link.svelte';
  import { lastMark, mark } from '../lib/marks.svelte';
  import { refresh } from '../lib/player.svelte';
  import { stack } from '../lib/stack.svelte';

  const TITLES = { current: 'Now', unfinished: 'Unfinished', new: 'Next', old: 'Older' };

  let sections = $derived(
    (['current', 'unfinished', 'new', 'old'] as const)
      .map((section) => ({ section, items: stack.items.filter((i) => i.section === section) }))
      .filter((s) => s.items.length),
  );

  $effect(() => {
    void refresh();
    const onvisible = () => document.visibilityState === 'visible' && void refresh();
    document.addEventListener('visibilitychange', onvisible);
    return () => document.removeEventListener('visibilitychange', onvisible);
  });

  function undo(): void {
    if (lastMark.episodeId) void mark({ episode_id: lastMark.episodeId, title: lastMark.title }, 'open');
  }
</script>

<main>
  <h1>Up next</h1>
  <InstallNote />
  {#if lastMark.episodeId}
    <p class="notice row">
      <span class="grow">{lastMark.mark === 'played' ? 'Marked as played' : 'Dismissed'}: {lastMark.title}</span>
      <button class="link" onclick={undo}>Undo</button>
    </p>
  {/if}
  {#each sections as { section, items } (section)}
    <h2>{TITLES[section]}</h2>
    <ul class="episodes">
      {#each items as item (item.episode_id)}<EpisodeRow episode={item} showName />{/each}
    </ul>
  {/each}
  {#if stack.total > stack.items.length}
    <p class="muted small">And {stack.total - stack.items.length} more.</p>
  {:else if stack.loaded && !stack.total}
    <p class="muted">Nothing to play. <Link href="/subscriptions">Add a podcast</Link></p>
  {/if}
</main>
