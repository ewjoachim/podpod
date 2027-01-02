<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';
  import { last, markPlayed } from './marks.svelte';
  import PlayedNotice from './PlayedNotice.svelte';
  import type { Playable } from './player.svelte';
  import PlayerCard from './PlayerCard.svelte';

  let { episode, onclose }: { episode: Playable; onclose: () => void } = $props();

  const markedBefore = last.played;

  function onclick(event: MouseEvent): void {
    if ((event.target as Element).closest('a')) onclose();
  }
</script>

<svelte:window onpopstate={onclose} />

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog class="sheet" aria-label={m.player()} {@attach (dialog) => dialog.showModal()} {onclose} {onclick}>
  <button class="icon" aria-label={m.close()} onclick={onclose}><Icon name="close" size={26} /></button>
  <PlayerCard {episode} menu={false} />
  <div class="stack-v">
    <button onclick={() => markPlayed(episode)}>{m.mark_as_played()}</button>
    <div class="row">
      <Link href="/episodes/{episode.episode_id}" class="button grow">{m.details()}</Link>
      <Link href="/subscriptions/{episode.subscription_id}" class="button grow">{m.go_to_podcast()}</Link>
    </div>
  </div>
  {#if last.played !== markedBefore}<PlayedNotice />{/if}
</dialog>
