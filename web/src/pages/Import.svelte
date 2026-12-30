<script lang="ts">
  import { api, errorMessage, type Subscription } from '../lib/api';
  import { parseFragment, parseOpml, type ImportEntry } from '../lib/import';
  import Link from '../lib/Link.svelte';
  import { route } from '../lib/router.svelte';

  type Item = ImportEntry & {
    status: 'ready' | 'importing' | 'imported' | 'known' | 'failed';
    sub?: Subscription;
    error?: string;
  };

  const SHORTCUT = 'https://www.icloud.com/shortcuts/cf271c3d6e8f417e9777acf8b21ffd64';
  // The shortcut is found by its name, and opens the address it's given followed by "#feeds=…".
  const runShortcut = `shortcuts://run-shortcut?name=podpod%20import&input=text&text=${encodeURIComponent(`${location.origin}/import`)}`;

  const toItems = (entries: ImportEntry[]): Item[] => entries.map((e) => ({ ...e, status: 'ready' }));

  let items: Item[] = $state(toItems(parseFragment(route.hash)));
  let error: string | null = $state(route.hash && !parseFragment(route.hash).length ? 'No podcasts in this link.' : null);
  let running = $state(false);

  let importable = $derived(items.filter((i) => i.url));
  let appleOnly = $derived(items.filter((i) => !i.url));
  let todo = $derived(importable.filter((i) => i.status === 'ready' || i.status === 'failed'));
  let finished = $derived(importable.filter((i) => i.status !== 'ready' && i.status !== 'importing').length);

  async function openFile(event: Event & { currentTarget: HTMLInputElement }): Promise<void> {
    const file = event.currentTarget.files?.[0];
    if (!file) return;
    items = toItems(parseOpml(await file.text()));
    error = items.length ? null : 'No podcasts found in this file. Is it an OPML export?';
  }

  /** One at a time: each new subscription ranks last, so this keeps the import order. */
  async function run(): Promise<void> {
    running = true;
    for (const item of todo) {
      item.status = 'importing';
      try {
        const { data, error: e, response } = await api.POST('/api/subscriptions', {
          body: { url: item.url!, start: 'now' },
        });
        item.sub = data;
        item.error = e && errorMessage(e);
        item.status = data ? 'imported' : response.status === 409 ? 'known' : 'failed';
      } catch {
        item.error = "Couldn't reach the server.";
        item.status = 'failed';
      }
    }
    running = false;
  }
</script>

<main>
  <h1>Import podcasts</h1>

  {#if error}<p class="notice error">{error}</p>{/if}

  {#if importable.length}
    <p class="muted">
      Added in this order after your current podcasts. New episodes come first, older ones when there's nothing new.
    </p>
    <div class="row">
      {#if running}
        <button class="primary" disabled>Importing… {finished}/{importable.length}</button>
        <span class="muted small">Keep this page open.</span>
      {:else if todo.length}
        <button class="primary" onclick={run}>
          {finished ? `Retry ${todo.length} failed` : `Import ${todo.length}`}
        </button>
      {/if}
      {#if finished && !running}<Link href="/subscriptions">See your subscriptions</Link>{/if}
    </div>
    <ul class="subs">
      {#each importable as item (item.url)}
        <li>
          <span class="grow break">
            {item.sub?.feed.title ?? item.title ?? item.url}
            {#if item.status === 'failed'}<br /><span class="error small">{item.error}</span>{/if}
          </span>
          <span class="muted small nowrap">
            {#if item.status === 'importing'}Importing…
            {:else if item.status === 'imported'}✓ {item.sub?.episode_count} episodes
            {:else if item.status === 'known'}Already subscribed
            {:else if item.status === 'failed'}Failed
            {/if}
          </span>
        </li>
      {/each}
    </ul>
  {/if}

  {#if appleOnly.length}
    <h2>Can't import</h2>
    <p class="muted small">These have no public feed: they're only available in Apple Podcasts.</p>
    <ul class="subs">
      {#each appleOnly as item (item.title)}<li>{item.title}</li>{/each}
    </ul>
  {/if}

  {#if !running}
    <h2>From another app</h2>
    <p class="muted small">Most podcast apps can export your subscriptions as an OPML file.</p>
    <input type="file" aria-label="OPML file" onchange={openFile} />

    <h2>From Apple Podcasts</h2>
    <p class="muted small">
      On your iPhone, install the shortcut once, keeping its name. Then use it to bring your podcasts here: you can
      check the list before importing.
    </p>
    <div class="row">
      <a class="button" href={SHORTCUT} target="_blank" rel="noreferrer">1. Install the shortcut</a>
      <a class="button" href={runShortcut}>2. Get my podcasts</a>
    </div>
  {/if}
</main>
