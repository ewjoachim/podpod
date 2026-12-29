<script lang="ts">
  import type { Me } from '../lib/api';

  let { me }: { me: Me } = $props();
</script>

<main>
  <h1>Up next</h1>
  <p class="muted">
    Hi {me.display_name ?? me.email}. Your listening stack will live here once subscriptions exist.
  </p>
</main>
