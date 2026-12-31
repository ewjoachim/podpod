<script lang="ts">
  import { m } from '../paraglide/messages.js';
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
  let error: string | null = $state(route.hash && !parseFragment(route.hash).length ? m.no_podcasts_in_link() : null);
  let running = $state(false);

  let importable = $derived(items.filter((i) => i.url));
  let appleOnly = $derived(items.filter((i) => !i.url));
  let todo = $derived(importable.filter((i) => i.status === 'ready' || i.status === 'failed'));
  let finished = $derived(importable.filter((i) => i.status !== 'ready' && i.status !== 'importing').length);

  async function openFile(event: Event & { currentTarget: HTMLInputElement }): Promise<void> {
    const file = event.currentTarget.files?.[0];
    if (!file) return;
    items = toItems(parseOpml(await file.text()));
    error = items.length ? null : m.no_podcasts_in_file();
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
        item.error = m.no_connection();
        item.status = 'failed';
      }
    }
    running = false;
  }
</script>

<main>
  <PageTitle title={m.import()} back="/subscriptions" />

  {#if error}<p class="notice error">{error}</p>{/if}

  {#if importable.length}
    <div class="row">
      {#if running}
        <button class="primary" disabled>{m.importing()} {finished}/{importable.length}</button>
        <span class="muted small">{m.keep_open()}</span>
      {:else if todo.length}
        <button class="primary" onclick={run}>
          {finished ? m.retry_failed({ count: todo.length }) : m.import_count({ count: todo.length })}
        </button>
      {/if}
      {#if finished && !running}<Link href="/subscriptions">{m.see_podcasts()}</Link>{/if}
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
            {#if item.status === 'importing'}{m.importing()}
            {:else if item.status === 'imported'}✓ {m.episode_count({ count: item.sub?.episode_count ?? 0 })}
            {:else if item.status === 'known'}{m.already_subscribed()}
            {:else if item.status === 'failed'}{m.failed()}
            {/if}
          </span>
        </li>
      {/each}
    </ul>
  {/if}

  {#if appleOnly.length}
    <h2>{m.cant_import()}</h2>
    <p class="muted small">{m.cant_import_note()}</p>
    <ul class="shows">
      {#each appleOnly as item (item.title)}<li>{item.title}</li>{/each}
    </ul>
  {/if}

  {#if !running}
    <h2>{m.from_apple()}</h2>
    <ol class="steps">
      <li>
        <strong>{m.install_shortcut()}</strong>
        <p class="muted small">{m.install_shortcut_note()}</p>
        <a class="button wide" href={SHORTCUT} target="_blank" rel="noreferrer">{m.install()}</a>
      </li>
      <li>
        <strong>{m.run_it()}</strong>
        <p class="muted small">{m.run_it_note()}</p>
        <a class="button primary wide" href={runShortcut}>{m.get_my_podcasts()}</a>
      </li>
    </ol>

    <h2>{m.from_other_app()}</h2>
    <p class="muted small">{m.from_other_app_note()}</p>
    <label class="button wide">{m.choose_file()}<input class="hidden" type="file" aria-label={m.opml_file()} onchange={openFile} /></label>
  {/if}
</main>
