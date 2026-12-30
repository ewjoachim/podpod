<script lang="ts" module>
  export type Action = { label: string; run: () => unknown };
</script>

<script lang="ts">
  import type { Snippet } from 'svelte';

  type Props = { actions: Action[]; label?: string; class?: string; children: Snippet };
  let { actions, label, class: className, children }: Props = $props();

  let open = $state(false);
  let button: HTMLButtonElement;

  /** Under the end of the button, or as low as the screen allows. */
  function show(menu: HTMLElement): () => void {
    menu.showPopover();
    const { bottom, right } = button.getBoundingClientRect();
    menu.style.left = `${Math.max(8, right - menu.offsetWidth)}px`;
    menu.style.top = `${Math.min(bottom, innerHeight - menu.offsetHeight - 80)}px`;
    menu.querySelector('button')?.focus({ preventScroll: true });
    const from = scrollY;
    const hide = () => Math.abs(scrollY - from) > 40 && menu.hidePopover();
    addEventListener('scroll', hide, { passive: true });
    return () => removeEventListener('scroll', hide);
  }

  function choose(action: Action): void {
    open = false;
    void action.run();
  }
</script>

<button bind:this={button} class={className} aria-label={label} aria-haspopup="menu" onclick={() => (open = true)}>
  {@render children()}
</button>
{#if open}
  <div class="menu" role="menu" popover="auto" {@attach show} ontoggle={(e) => e.newState === 'closed' && (open = false)}>
    {#each actions as action (action.label)}
      <button role="menuitem" onclick={() => choose(action)}>{action.label}</button>
    {/each}
  </div>
{/if}
