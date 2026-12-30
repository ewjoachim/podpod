<script lang="ts">
  import { api, errorMessage, type Subscription, type SubscriptionPatch } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import Link from '../lib/Link.svelte';
  import PageTitle from '../lib/PageTitle.svelte';
  import { navigate } from '../lib/router.svelte';

  const SPEEDS = [0.8, 1, 1.1, 1.2, 1.3, 1.5, 1.75, 2];

  /** `beside`: the podcast, when this is a panel next to its page rather than a page. */
  type Props = { id: string; beside?: Subscription; onchange?: () => unknown };
  let { id, beside, onchange }: Props = $props();
  let sub: Subscription | undefined = $state();
  let error: string | null = $state(null);
  let refreshing = $state(false);
  const path = () => ({ params: { path: { subscription_id: id } } });

  async function load(): Promise<void> {
    const { data, error: e } = await api.GET('/api/subscriptions');
    sub = data?.find((x) => x.id === id);
    error = e ? errorMessage(e) : null;
  }

  $effect(() => {
    if (beside) sub = beside;
    else void load();
  });

  /** Every setting saves by itself. */
  async function patch(body: SubscriptionPatch): Promise<void> {
    try {
      const { data, error: e } = await api.PATCH('/api/subscriptions/{subscription_id}', { ...path(), body });
      if (data) sub = data;
      onchange?.();
      error = e ? errorMessage(e) : null;
    } catch {
      error = "No connection. Not saved.";
    }
  }

  async function refresh(): Promise<void> {
    refreshing = true;
    await api.POST('/api/subscriptions/{subscription_id}/refresh', path());
    refreshing = false;
    await load();
    onchange?.();
  }

  async function unsubscribe(): Promise<void> {
    if (!confirm(`Unsubscribe from ${sub?.feed.title}?`)) return;
    await api.DELETE('/api/subscriptions/{subscription_id}', path());
    navigate('/subscriptions');
  }

  type Changed = Event & { currentTarget: HTMLInputElement };
  const seconds = (event: Changed): number => {
    const { valueAsNumber } = event.currentTarget;
    return Math.min(600, Math.max(0, Math.round(valueAsNumber || 0)));
  };
  const words = (event: Changed): string[] => event.currentTarget.value.split(',').map((w) => w.trim()).filter(Boolean);
  const minutes = (event: Changed): number | null => Math.round(event.currentTarget.valueAsNumber * 60) || null;
  const toMinutes = (s?: number | null): number | '' => (s ? s / 60 : '');
  /** They're saved together, so each change waits for the one before. */
  let saving = Promise.resolve();
  function filter(change: Partial<Subscription['filters']>): void {
    saving = saving.then(() => patch({ filters: { ...sub!.filters, ...change } }));
  }
  // <input type="date"> wants YYYY-MM-DD, which is how Swedish writes dates.
  const toInput = (iso?: string | null): string => (iso ? new Date(iso).toLocaleDateString('sv-SE') : '');
  const fromInput = ({ currentTarget: { value } }: Changed): string | null =>
    value ? new Date(`${value}T00:00`).toISOString() : null;
</script>

<svelte:element this={beside ? 'aside' : 'main'} class={beside && 'panel'}>
  {#if beside}<h2>Settings</h2>{:else}<PageTitle title="Settings" back="/subscriptions/{id}" />{/if}
  {#if error}<p class="notice error">{error}</p>{/if}
  {#if sub}
    <div class={['row', hue(id)]} hidden={!!beside}>
      <Artwork url={sub.feed.artwork_url} size={44} />
      <strong class="show-name">{sub.feed.title ?? sub.feed.url}</strong>
    </div>

    <h2 class="small muted">Episodes</h2>
    <div class="card fields">
      <label>
        <span>
          New since
          {#if !sub.pivot_at}<br /><span class="muted small">All episodes are considered “new”</span>{/if}
        </span>
        <input type="date" value={toInput(sub.pivot_at)} onchange={(e) => patch({ pivot_at: fromInput(e) })} />
      </label>
    </div>

    <h2 class="small muted">Filters</h2>
    <div class="card fields">
      <label>
        <span>Only titles with</span>
        <input type="text" placeholder="Full show" value={sub.filters.only?.join(', ')} onchange={(e) => filter({ only: words(e) })} />
      </label>
      <label>
        <span>Skip titles with</span>
        <input type="text" placeholder="Best-of, Rerun" value={sub.filters.skip?.join(', ')} onchange={(e) => filter({ skip: words(e) })} />
      </label>
      <label>
        <span class="grow">Longer than</span>
        <input type="number" inputmode="numeric" min="0" value={toMinutes(sub.filters.min_duration_s)} onchange={(e) => filter({ min_duration_s: minutes(e) })} />
        min
      </label>
      <label>
        <span class="grow">Shorter than</span>
        <input type="number" inputmode="numeric" min="0" value={toMinutes(sub.filters.max_duration_s)} onchange={(e) => filter({ max_duration_s: minutes(e) })} />
        min
      </label>
    </div>

    <h2 class="small muted">Playback</h2>
    <div class="card fields">
      <label>
        Speed
        <select
          value={sub.speed ?? 1}
          onchange={(e) => patch({ speed: +e.currentTarget.value === 1 ? null : +e.currentTarget.value })}
        >
          {#each SPEEDS as speed (speed)}<option value={speed}>{speed}×</option>{/each}
        </select>
      </label>
      <label>
        <span class="grow">Skip at start</span>
        <input type="number" inputmode="numeric" min="0" max="600" value={sub.trim_start_s} onchange={(e) => patch({ trim_start_s: seconds(e) })} />
        s
      </label>
      <label>
        <span class="grow">Skip at end</span>
        <input type="number" inputmode="numeric" min="0" max="600" value={sub.trim_end_s} onchange={(e) => patch({ trim_end_s: seconds(e) })} />
        s
      </label>
      <Link href="/subscriptions/{id}/skips">Try skips on the last episodes</Link>
    </div>

    <h2 class="small muted">Podcast</h2>
    <div class="card fields">
      <label>
        <span>Paused<br /><span class="muted small">Not in Up next</span></span>
        <input type="checkbox" checked={sub.paused} onchange={(e) => patch({ paused: e.currentTarget.checked })} />
      </label>
      <button onclick={refresh} disabled={refreshing}>{refreshing ? 'Refreshing…' : 'Refresh'}</button>
    </div>
    <button class="link error" onclick={unsubscribe}>Unsubscribe</button>
  {/if}
</svelte:element>
