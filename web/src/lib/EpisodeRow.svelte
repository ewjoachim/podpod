<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Artwork from './Artwork.svelte';
  import { downloads } from './downloads.svelte';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import MenuButton, { type Action } from './MenuButton.svelte';
  import { player, type Playable } from './player.svelte';

  type Props = {
    episode: Playable;
    actions: Action[];
    /** Tapping the episode does this, instead of opening its page. */
    onpick?: () => unknown;
    picked?: boolean;
    hue: string;
    time?: string;
    /** Shown before the title: the podcast, when the list mixes several. */
    artwork?: string | null;
    above?: string;
    /** After `above`, and never cut. */
    date?: string;
    note?: string;
    pill?: string;
    dim?: boolean;
    first?: boolean;
    last?: boolean;
  };
  let { episode, actions, onpick, picked, hue, time, artwork, above, date, note, pill, dim, first, last }: Props = $props();

  let current = $derived(player.episode?.episode_id === episode.episode_id);
</script>

<li class={[hue, { dim, current, first, last, picked }]}>
  {#if time !== undefined}<span class="time">{time}</span>{/if}
  <span class="rail"></span>
  {#if onpick}
    <button class="episode" onclick={onpick}>{@render about()}</button>
  {:else}
    <Link href="/episodes/{episode.episode_id}" class="episode">{@render about()}</Link>
    <MenuButton class="icon muted" label={m.more_title({ title: episode.title })} {actions}><Icon name="more" size={20} /></MenuButton>
  {/if}
</li>

{#snippet about()}
  {#if artwork !== undefined}<Artwork url={artwork} size={38} />{/if}
  <span class="grow">
    {#if above}
      <span class="above muted small"><span class="ellipsis">{above}</span>{#if date}<span>&nbsp;· {date}</span>{/if}</span>
    {/if}
    <span class="ellipsis title">{episode.title}</span>
    {#if note}<span class="ellipsis muted small">{note}</span>{/if}
  </span>
  {#if pill}<span class="pill small">{pill}</span>{/if}
  {#if downloads.has(episode.episode_id)}<span class="muted"><Icon name="saved" size={16} label={m.on_this_device()} /></span>{/if}
{/snippet}
