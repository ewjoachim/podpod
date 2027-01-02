<script lang="ts">
  import { m } from './paraglide/messages.js';
  import { api, type Me } from './lib/api';
  import Link from './lib/Link.svelte';
  import SideColumn from './lib/SideColumn.svelte';
  import { wide } from './lib/screen';
  import PlayerBar from './lib/PlayerBar.svelte';
  import { upFirst } from './lib/player.svelte';
  import { navigate, route } from './lib/router.svelte';
  import AddSubscription from './pages/AddSubscription.svelte';
  import Admin from './pages/Admin.svelte';
  import Creator from './pages/Creator.svelte';
  import EpisodeDetail from './pages/EpisodeDetail.svelte';
  import Import from './pages/Import.svelte';
  import Invite from './pages/Invite.svelte';
  import Login from './pages/Login.svelte';
  import PodcastDetails from './pages/PodcastDetails.svelte';
  import Skips from './pages/Skips.svelte';
  import Stack from './pages/Stack.svelte';
  import SubscriptionDetail from './pages/SubscriptionDetail.svelte';
  import SubscriptionSettings from './pages/SubscriptionSettings.svelte';
  import Subscriptions from './pages/Subscriptions.svelte';

  let me: Me | null | undefined = $state(); // undefined = still loading

  const ME = 'me';
  // Signing in comes back to "/" without the fragment that holds the list to import.
  const PENDING_IMPORT = 'pending-import';

  async function loadMe(): Promise<void> {
    try {
      const { data, response } = await api.GET('/api/me');
      if (!data && response.status !== 401) throw new Error(response.statusText);
      me = data ?? null;
      if (data) localStorage.setItem(ME, JSON.stringify(data));
    } catch {
      // Offline: whoever was signed in last can still listen.
      me = JSON.parse(localStorage.getItem(ME) ?? 'null');
    }
    if (!me) {
      if (route.path === '/import' && route.hash) sessionStorage.setItem(PENDING_IMPORT, route.hash);
      return;
    }
    const pending = sessionStorage.getItem(PENDING_IMPORT);
    sessionStorage.removeItem(PENDING_IMPORT);
    if (pending && route.path === '/') navigate(`/import${pending}`);
  }

  $effect(() => {
    loadMe();
  });

  let inviteToken = $derived(route.path.match(/^\/invite\/([^/]+)$/)?.[1]);
  let [, subscriptionId, subpage] = $derived(
    route.path.match(/^\/subscriptions\/([^/]+)(?:\/(settings|skips))?$/) ?? [],
  );
  let episodeId = $derived(route.path.match(/^\/episodes\/([^/]+)$/)?.[1]);
  let page: 'admin' | 'add' | 'creator' | 'details' | 'episode' | 'import' | 'podcasts' | 'podcast' | 'stack' = $derived.by(() => {
    if (route.path === '/admin' && me?.is_admin) return 'admin';
    if (route.path === '/import') return 'import';
    if (route.path === '/subscriptions') return 'podcasts';
    if (route.path === '/subscriptions/add') return 'add';
    if (route.path === '/podcast') return 'details';
    if (route.path === '/creator') return 'creator';
    if (episodeId) return 'episode';
    return subscriptionId ? 'podcast' : 'stack';
  });
  let playerEpisode = $derived(upFirst());
  let params = $derived(new URLSearchParams(route.search));
  let query = $derived(params.get('q') ?? '');
</script>

{#if inviteToken}
  <Invite token={decodeURIComponent(inviteToken)} />
{:else if me === undefined}
  <!-- loading -->
{:else if me === null || route.path === '/login'}
  <Login />
{:else}
  {#if wide.current}<SideColumn {me} {page} />{/if}
  {#if page === 'admin'}
    <Admin {me} />
  {:else if page === 'import'}
    {#key route.hash}<Import />{/key}
  {:else if page === 'podcasts'}
    <Subscriptions {me} />
  {:else if page === 'add'}
    {#key query}<AddSubscription {query} />{/key}
  {:else if page === 'details'}
    {#key route.search}<PodcastDetails url={params.get('url') ?? ''} name={params.get('name') ?? ''} />{/key}
  {:else if page === 'creator'}
    {#key route.search}<Creator name={params.get('name') ?? ''} url={params.get('url') ?? ''} />{/key}
  {:else if page === 'episode'}
    {#key episodeId}<EpisodeDetail id={episodeId!} />{/key}
  {:else if page === 'podcast'}
    {#key route.path}
      {#if subpage === 'settings'}<SubscriptionSettings id={subscriptionId!} />
      {:else if subpage === 'skips'}<Skips id={subscriptionId!} />
      {:else}<SubscriptionDetail id={subscriptionId!} />{/if}
    {/key}
  {:else}
    <Stack />
  {/if}
  {#if !wide.current}
    <footer class="bottom">
      {#if playerEpisode}<PlayerBar episode={playerEpisode} />{/if}
      <nav>
        <Link href="/" current={page === 'stack'}>{m.listen()}</Link>
        <Link href="/subscriptions" current={page !== 'stack'}>{m.podcasts()}</Link>
      </nav>
    </footer>
  {/if}
{/if}
