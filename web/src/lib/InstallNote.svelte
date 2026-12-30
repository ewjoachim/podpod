<script lang="ts">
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
    <p><strong>Install podpod on your iPhone to listen offline</strong></p>
    <p>
      In Safari, tap <strong>⋯</strong>, then <strong>Share</strong>, then <strong>Add to Home Screen</strong>. Keep
      “Open as Web App” checked.
    </p>
    <button class="link" onclick={hide}>Don't show again</button>
  </div>
{/if}
