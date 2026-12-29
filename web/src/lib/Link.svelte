<script lang="ts">
  import type { Snippet } from 'svelte';
  import { navigate } from './router.svelte';

  let { href, children }: { href: string; children: Snippet } = $props();

  function onclick(event: MouseEvent): void {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    navigate(href);
  }
</script>

<a {href} {onclick}>{@render children()}</a>
