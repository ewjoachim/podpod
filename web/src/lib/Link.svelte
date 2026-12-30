<script lang="ts">
  import type { Snippet } from 'svelte';
  import { navigate } from './router.svelte';

  type Props = { href: string; class?: string; label?: string; current?: boolean; children: Snippet };
  let { href, class: className, label, current = false, children }: Props = $props();

  function onclick(event: MouseEvent): void {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    navigate(href);
  }
</script>

<a {href} class={className} aria-label={label} aria-current={current ? 'page' : undefined} {onclick}>{@render children()}</a>
