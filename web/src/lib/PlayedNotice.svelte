<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { last, reopen } from './marks.svelte';
</script>

{#if last.played}
  <p class="notice row">
    <span class="grow">{m.marked_as_played({ title: last.played.title })}</span>
    <button class="link" onclick={() => reopen(last.played!.episode_id)}>{m.undo()}</button>
  </p>
{/if}
