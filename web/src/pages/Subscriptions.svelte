<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import { flip } from 'svelte/animate';
  import { fromAction } from 'svelte/attachments';
  import { dragHandle, dragHandleZone, TRIGGERS, type DndEvent } from 'svelte-dnd-action';
  import { api, errorMessage, serverMessage, type Me, type Subscription } from '../lib/api';
  import Artwork from '../lib/Artwork.svelte';
  import { hue } from '../lib/colors';
  import Icon from '../lib/Icon.svelte';
  import Link from '../lib/Link.svelte';
  import { wide } from '../lib/screen';
  import SearchField from '../lib/SearchField.svelte';
  import { signOut, version } from '../lib/session';

  const FLIP_MS = 150;

  let { me }: { me: Me } = $props();
  let subs: Subscription[] = $state([]);
  let saved: Subscription[] = [];
  let error: string | null = $state(null);
  /** On a touch screen. With a mouse, the handles show under it. */
  let reordering = $state(false);

  async function load(): Promise<void> {
    const { data, error: e } = await api.GET('/api/subscriptions');
    subs = saved = data ?? [];
    error = e ? errorMessage(e) : null;
  }

  $effect(() => {
    load();
  });

  /** Outside of the list, the podcast stays at its last place instead of going back to the first one. */
  function drag({ detail }: CustomEvent<DndEvent<Subscription>>): void {
    const left: string[] = [TRIGGERS.DRAGGED_LEFT, TRIGGERS.DRAGGED_LEFT_ALL];
    if (!left.includes(detail.info.trigger)) subs = detail.items;
  }

  async function drop({ detail }: CustomEvent<DndEvent<Subscription>>): Promise<void> {
    subs = detail.items;
    const i = subs.findIndex((sub) => sub.id === detail.info.id);
    try {
      const { error: e } = await api.POST('/api/subscriptions/{subscription_id}/move', {
        params: { path: { subscription_id: detail.info.id } },
        body: { after_id: subs[i - 1]?.id ?? null },
      });
      error = e ? errorMessage(e) : null;
    } catch {
      error = m.no_connection();
    }
    if (error) subs = saved;
    else saved = detail.items;
  }
</script>

<main>
  <div class="row title-row">
    <h1 class="grow">{m.podcasts()}</h1>
    <Link href="/import" class="button">{m.import()}</Link>
  </div>
  <SearchField />
  {#if error}<p class="notice error">{error}</p>{/if}

  {#if subs.length}
    <div class="row heading">
      <h2 class="grow">{m.your_order()}</h2>
      <button class="link touch-only" onclick={() => (reordering = !reordering)}>{reordering ? m.done() : m.reorder()}</button>
    </div>
    <ol
      class={['shows', { reordering }]}
      aria-label={m.your_order()}
      {@attach fromAction(dragHandleZone<Subscription>, () => ({ items: subs, flipDurationMs: FLIP_MS, dropTargetStyle: {} }))}
      onconsider={drag}
      onfinalize={drop}
    >
      {#each subs as sub, i (sub.id)}
        <li class={['show', hue(sub.id)]} aria-label={sub.feed.title} animate:flip={{ duration: FLIP_MS }}>
          <span class="rank muted">{i + 1}</span>
          <span class="handle muted" {@attach fromAction(dragHandle)} aria-label={m.move({ title: sub.feed.title ?? '' })}><Icon name="drag" /></span>
          <Link href="/subscriptions/{sub.id}" class="row">
            <Artwork url={sub.feed.artwork_url} size={50} />
            <span class="grow">
              <strong class="ellipsis show-name">{sub.feed.title ?? sub.feed.url}</strong>
              <span class="muted small">{m.counts({ following: sub.following_count, backlog: sub.backlog_count })}{sub.paused ? ` · ${m.paused_note()}` : ''}</span>
              {#if sub.feed.last_error}<span class="error small">{serverMessage(sub.feed.last_error)}</span>{/if}
            </span>
            <span class="muted"><Icon name="next" size={18} /></span>
          </Link>
        </li>
      {/each}
    </ol>
  {/if}

  {#if !wide.current}
    <p class="row links">
      {#if me.is_admin}<Link href="/admin">Admin</Link>{/if}
      <button class="link" onclick={signOut}>{m.sign_out()}</button>
      <span class="version muted small">{version}</span>
    </p>
  {/if}
</main>
