declare namespace svelteHTML {
  interface HTMLAttributes<T> {
    onconsider?: (event: CustomEvent<import('svelte-dnd-action').DndEvent<import('./lib/api').Subscription>>) => void;
    onfinalize?: (event: CustomEvent<import('svelte-dnd-action').DndEvent<import('./lib/api').Subscription>>) => void;
  }
}
