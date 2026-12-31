<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { installed } from './downloads.svelte';

  const HIDDEN = 'install-note-hidden';

  let visible = $state(!installed && navigator.userAgent.includes('iPhone') && !localStorage.getItem(HIDDEN));

  function hide(): void {
    localStorage.setItem(HIDDEN, '1');
    visible = false;
  }
</script>

{#if visible}
  <div class="notice">
    <p><strong>{m.install_title()}</strong></p>
    <p>{m.install_steps()}</p>
    <button class="link" onclick={hide}>{m.dont_show_again()}</button>
  </div>
{/if}
