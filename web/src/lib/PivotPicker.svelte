<script lang="ts">
  import { tick } from 'svelte';
  import { day, type Episode } from './api';

  /** `episodes`, oldest first, scroll past a fixed marker: what's below it is new. */
  type Props = {
    episodes: Episode[];
    pivot: string | null | undefined;
    hue: string;
    onsave: (pivot: string | null) => unknown;
    oncancel: () => void;
  };
  let { episodes, pivot, hue, onsave, oncancel }: Props = $props();

  const ROW = 52;
  const before = (at: string | null | undefined): number =>
    at ? episodes.filter((ep) => Date.parse(ep.pub_date) < Date.parse(at)).length : 0;

  // svelte-ignore state_referenced_locally
  const start = before(pivot);
  let older = $state(start);
  let height = $state(0);
  let scroller: HTMLElement;

  let first = $derived(episodes[older]);
  let label = $derived(
    !older ? 'New from the beginning' : first ? `New since ${day(first.pub_date)}` : 'New from now on',
  );

  function show(dialog: HTMLDialogElement): void {
    dialog.showModal();
    height = scroller.clientHeight;
    void tick().then(() => (scroller.scrollTop = start * ROW));
  }

  function onscroll({ currentTarget }: { currentTarget: HTMLElement }): void {
    older = Math.min(episodes.length, Math.max(0, Math.round(currentTarget.scrollTop / ROW)));
  }

  function save(): void {
    if (older === start) return oncancel();
    onsave(older ? (first?.pub_date ?? new Date().toISOString()) : null);
  }
</script>

<svelte:window onresize={() => (height = scroller.clientHeight)} />

<dialog class={['picker', hue]} aria-label="Where new episodes start" {@attach show} onclose={oncancel}>
  <p class="muted">Scroll the episodes past the marker.</p>
  <div class="window">
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="scroller" bind:this={scroller} {onscroll} tabindex="0" role="group" aria-label="Episodes" style:--half="{height / 2}px">
      <ul class="line">
        {#each episodes as ep, i (ep.id)}
          <li class={{ dashed: i < older, above: i < older, first: i === 0, last: i === episodes.length - 1 }}>
            <span class="rail"></span>
            <span class="grow">
              <span class="ellipsis">{ep.title}</span>
              <span class="muted small">{day(ep.pub_date)}</span>
            </span>
          </li>
        {/each}
      </ul>
    </div>
    <div class="pivot" aria-live="polite">{label}</div>
  </div>
  <p class="muted">{older} older · {episodes.length - older} new</p>
  <div class="row actions">
    <button class="grow" onclick={oncancel}>Cancel</button>
    <button class="primary grow" onclick={save}>Done</button>
  </div>
</dialog>
