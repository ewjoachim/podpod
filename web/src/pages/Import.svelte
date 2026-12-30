<script lang="ts">
  import { api, errorMessage, type Subscription } from '../lib/api';
  import { parseFragment, parseOpml, type ImportEntry } from '../lib/import';
  import Link from '../lib/Link.svelte';
  import PageTitle from '../lib/PageTitle.svelte';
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
  <PageTitle title="Import podcasts" back="/subscriptions" />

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
      {#if finished && !running}<Link href="/subscriptions">See your podcasts</Link>{/if}
    </div>
    <ul class="shows">
      {#each importable as item (item.url)}
        <li>
          <span class="grow break">
            {#if item.sub}
              <Link href="/subscriptions/{item.sub.id}">{item.sub.feed.title ?? item.url}</Link>
            {:else}{item.title ?? item.url}{/if}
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
    <ul class="shows">
      {#each appleOnly as item (item.title)}<li>{item.title}</li>{/each}
    </ul>
  {/if}

  {#if !running}
    <h2>From Apple Podcasts</h2>
    <ol class="steps">
      <li>
        <strong>Install the shortcut</strong>
        <p class="muted small">Only once, on your iPhone. Keep its name as it is.</p>
        <a class="button wide" href={SHORTCUT} target="_blank" rel="noreferrer">Install</a>
      </li>
      <li>
        <strong>Get your podcasts</strong>
        <p class="muted small">You’ll see the list here before anything is added.</p>
        <a class="button primary wide" href={runShortcut}>Get my podcasts</a>
      </li>
    </ol>

    <h2>From another app</h2>
    <p class="muted small">Export your subscriptions there as an OPML file, then open it here.</p>
    <label class="button wide">Choose a file<input class="hidden" type="file" aria-label="OPML file" onchange={openFile} /></label>
  {/if}
</main>
