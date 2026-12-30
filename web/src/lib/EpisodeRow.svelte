<script lang="ts">
  import { downloads } from './downloads.svelte';
  import Icon from './Icon.svelte';
  import MenuButton, { type Action } from './MenuButton.svelte';
  import { player, type Playable } from './player.svelte';

  type Props = {
    episode: Playable;
    actions: Action[];
    hue: string;
    time?: string;
    note?: string;
    dashed?: boolean;
    dim?: boolean;
    first?: boolean;
    last?: boolean;
  };
  let { episode, actions, hue, time, note, dashed, dim, first, last }: Props = $props();

  let current = $derived(player.episode?.episode_id === episode.episode_id);
</script>

<li class={[hue, { dashed, dim, current, first, last }]}>
  {#if time !== undefined}<span class="time">{time}</span>{/if}
  <span class="rail"></span>
  <MenuButton class="episode" {actions}>
    <span class="grow">
      <span class="ellipsis">{episode.title}</span>
      {#if note}<span class="ellipsis muted small">{note}</span>{/if}
    </span>
    {#if downloads.has(episode.episode_id)}<span class="muted"><Icon name="saved" size={16} label="On this device" /></span>{/if}
    <span class="muted"><Icon name="more" size={20} /></span>
  </MenuButton>
</li>
