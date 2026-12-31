<script lang="ts">
  import { duration } from './api';
  import { downloads } from './downloads.svelte';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import MenuButton, { type Action } from './MenuButton.svelte';
  import { player, type Playable } from './player.svelte';

  type Props = {
    episode: Playable;
    actions: Action[];
    /** Buttons that show under the mouse, instead of a menu. */
    inline?: boolean;
    /** Tapping the episode does this, instead of opening the menu. */
    onpick?: () => unknown;
    picked?: boolean;
    hue: string;
    time?: string;
    note?: string;
    pill?: string;
    dim?: boolean;
    first?: boolean;
    last?: boolean;
  };
  let { episode, actions, inline, onpick, picked, hue, time, note, pill, dim, first, last }: Props = $props();

  let current = $derived(player.episode?.episode_id === episode.episode_id);
</script>

<li class={[hue, { dim, current, first, last, picked }]}>
  {#if time !== undefined}<span class="time">{time}</span>{/if}
  <span class="rail"></span>
  {#if inline}
    <div class="episode">
      {@render about()}
      <span class="row actions">
        {#each actions as { label, run } (label)}<button aria-label="{label}: {episode.title}" onclick={run}>{label}</button>{/each}
      </span>
      <span class="length muted small">{duration(episode.duration_s)}</span>
    </div>
  {:else if onpick}
    <button class="episode" onclick={onpick}>{@render about()}</button>
  {:else}
    <MenuButton class="episode" {actions}>
      {@render about()}
      <span class="muted"><Icon name="more" size={20} /></span>
    </MenuButton>
  {/if}
</li>

{#snippet about()}
  <span class="grow">
    {#if inline}<Link href="/episodes/{episode.episode_id}" class="ellipsis">{episode.title}</Link>
    {:else}<span class="ellipsis">{episode.title}</span>{/if}
    {#if note}<span class="ellipsis muted small">{note}</span>{/if}
  </span>
  {#if pill}<span class="pill small">{pill}</span>{/if}
  {#if downloads.has(episode.episode_id)}<span class="muted"><Icon name="saved" size={16} label="On this device" /></span>{/if}
{/snippet}
