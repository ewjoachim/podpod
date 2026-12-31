<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { clock, day, type Episode } from './api';
  import Icon from './Icon.svelte';

  const WINDOW_S = 120;
  const LEAD_IN_S = 5;

  /** One episode, to hear where a skip cuts it. `heard`: the skip that would cut where it's playing. */
  type Props = {
    episode: Episode;
    side: 'start' | 'end';
    skip: number;
    active: boolean;
    heard: number | null;
    onplay: () => void;
  };
  let { episode, side, skip, active, heard = $bindable(), onplay }: Props = $props();

  let audio: HTMLAudioElement;
  let paused = $state(true);
  let position = $state(0);
  let duration = $state(NaN);
  let waiting = $state(false);
  let failed = $state(false);

  let ready = $derived(Number.isFinite(duration));
  let shown = $derived(Math.min(ready ? duration : WINDOW_S, Math.max(WINDOW_S, skip + 30)));
  let from = $derived(side === 'start' || !ready ? 0 : duration - shown);
  let cut = $derived(side === 'start' ? skip : Math.max(0, (ready ? duration : shown) - skip));
  let percent = $derived((100 * (cut - from)) / shown);

  /** At the start, plays what comes after the cut. At the end, plays up to it. */
  function play(): void {
    onplay();
    failed = false;
    if (ready) rewind();
    waiting = !ready;
    audio.play().catch((e: DOMException) => {
      if (e.name !== 'AbortError') waiting = false;
    });
  }

  function rewind(): void {
    audio.currentTime = side === 'start' ? cut : Math.max(0, cut - LEAD_IN_S);
  }

  function ontimeupdate(): void {
    const before = position;
    position = audio.currentTime;
    if (active) heard = Math.max(0, Math.round(side === 'start' ? position : duration - position));
    const crossed = before < cut && position >= cut && position - before < 1;
    if (side === 'end' && !audio.paused && crossed) audio.pause();
  }

  $effect(() => {
    if (!active) audio.pause();
  });

  // Hearing a change right away is the point.
  let last = '';
  $effect(() => {
    const now = `${side} ${skip}`;
    if (last && last !== now && !audio.paused) rewind();
    last = now;
  });
</script>

<div class="card skip">
  <!-- svelte-ignore a11y_media_has_caption -->
  <audio
    bind:this={audio}
    src="/api/episodes/{episode.id}/audio"
    preload="metadata"
    onloadedmetadata={() => {
      duration = audio.duration;
      if (waiting) rewind();
    }}
    onplaying={() => (waiting = paused = false)}
    onpause={() => (paused = true)}
    onerror={() => {
      failed = true;
      waiting = false;
    }}
    {ontimeupdate}
  ></audio>
  <div class="row">
    <button
      class={['round', { primary: !paused }]}
      aria-label={(paused ? m.play_title : m.pause_title)({ title: episode.title })}
      onclick={() => (paused ? play() : audio.pause())}
    >
      {#if waiting}…{:else}<Icon name={paused ? 'play' : 'pause'} size={20} />{/if}
    </button>
    <span class="grow">
      <strong class="ellipsis">{episode.title}</strong>
      <span class={['small', failed ? 'error' : 'muted']}>
        {#if failed}{m.audio_failed()}
        {:else if waiting}{m.loading()}
        {:else if !paused}{clock(position)}
        {:else}{day(episode.pub_date)}{/if}
      </span>
    </span>
  </div>
  <div class="cut-bar" style:--cut="{percent}%">
    <input
      type="range"
      class={side}
      aria-label={m.position_in({ title: episode.title })}
      min={from}
      max={from + shown}
      step="0.1"
      value={Math.min(from + shown, Math.max(from, position))}
      disabled={!ready}
      oninput={(e) => {
        onplay();
        audio.currentTime = e.currentTarget.valueAsNumber;
      }}
    />
  </div>
</div>
