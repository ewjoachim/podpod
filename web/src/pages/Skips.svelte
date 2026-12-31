<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { api, errorMessage, type Episode, type Subscription } from '../lib/api';
  import { hue } from '../lib/colors';
  import PageTitle from '../lib/PageTitle.svelte';
  import { pause } from '../lib/player.svelte';
  import SkipPreview from '../lib/SkipPreview.svelte';

  const EPISODES = 3;
  const MAX_S = 600;
  const SAVE_AFTER_MS = 400;

  let { id }: { id: string } = $props();
  let sub: Subscription | undefined = $state();
  let episodes: Episode[] = $state([]);
  let side: 'start' | 'end' = $state('start');
  let active: string | null = $state(null);
  let heard: number | null = $state(null);
  let error: string | null = $state(null);
  const path = () => ({ params: { path: { subscription_id: id } } });

  let skip = $derived(sub ? (side === 'start' ? sub.trim_start_s : sub.trim_end_s) : 0);

  async function load(): Promise<void> {
    const [s, e] = await Promise.all([
      api.GET('/api/subscriptions'),
      api.GET('/api/subscriptions/{subscription_id}/episodes', path()),
    ]);
    sub = s.data?.find((x) => x.id === id);
    episodes = (e.data ?? [])
      .filter((ep) => !ep.is_video && !ep.gone_from_feed)
      .sort((a, b) => Date.parse(b.pub_date) - Date.parse(a.pub_date))
      .slice(0, EPISODES);
    error = e.error ? errorMessage(e.error) : null;
  }

  $effect(() => {
    load();
    return () => {
      if (timer) void save();
    };
  });

  let timer = 0;

  async function save(): Promise<void> {
    clearTimeout(timer);
    timer = 0;
    const { trim_start_s, trim_end_s } = sub!;
    try {
      const { error: e } = await api.PATCH('/api/subscriptions/{subscription_id}', {
        ...path(),
        body: { trim_start_s, trim_end_s },
        keepalive: true,
      });
      error = e ? errorMessage(e) : null;
    } catch {
      error = m.not_saved();
    }
  }

  function set(seconds: number): void {
    const value = Math.min(MAX_S, Math.max(0, seconds));
    if (side === 'start') sub!.trim_start_s = value;
    else sub!.trim_end_s = value;
    clearTimeout(timer);
    timer = window.setTimeout(save, SAVE_AFTER_MS);
  }

  function show(other: 'start' | 'end'): void {
    side = other;
    active = heard = null;
  }

  function activate(episode: Episode): void {
    pause();
    active = episode.id;
  }
</script>

<main>
  <PageTitle title={m.skips()} back="/subscriptions/{id}/settings" />
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if sub}
    <div class="segments">
      <button aria-pressed={side === 'start'} onclick={() => show('start')}>{m.start()}</button>
      <button aria-pressed={side === 'end'} onclick={() => show('end')}>{m.end()}</button>
    </div>
    <p class="row skip-value">
      <strong class="grow">{side === 'start' ? m.skip_at_start() : m.skip_at_end()}</strong>
      <output>{skip}s</output>
    </p>
    <div class="row">
      {#each [-5, -1, 1, 5] as delta (delta)}
        <button class="grow" aria-label={(delta < 0 ? m.remove_seconds : m.add_seconds)({ seconds: Math.abs(delta) })} onclick={() => set(skip + delta)}>
          {delta < 0 ? '−' : '+'}{Math.abs(delta)}
        </button>
      {/each}
    </div>
    <div class={hue(id)}>
      {#each episodes as episode (episode.id)}
        <SkipPreview {episode} {side} {skip} active={active === episode.id} bind:heard onplay={() => activate(episode)} />
      {/each}
    </div>
    <button class="primary wide" disabled={heard === null} onclick={() => set(heard!)}>{m.cut_here()}</button>
  {/if}
</main>
