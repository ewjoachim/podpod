<script lang="ts">
  import { api, logout, type Me } from './lib/api';
  import { clearDownloads } from './lib/downloads.svelte';
  import { flush } from './lib/outbox';
  import Link from './lib/Link.svelte';
  import PlayerBar from './lib/PlayerBar.svelte';
  import { stop } from './lib/player.svelte';
  import { navigate, route } from './lib/router.svelte';
  import Admin from './pages/Admin.svelte';
  import Import from './pages/Import.svelte';
  import Invite from './pages/Invite.svelte';
  import Login from './pages/Login.svelte';
  import Stack from './pages/Stack.svelte';
  import SubscriptionDetail from './pages/SubscriptionDetail.svelte';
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

  async function signOut(): Promise<void> {
    stop();
    await flush();
    await logout();
    await clearDownloads();
    localStorage.clear();
    location.assign('/login');
  }

  let inviteToken = $derived(route.path.match(/^\/invite\/([^/]+)$/)?.[1]);
  let subscriptionId = $derived(route.path.match(/^\/subscriptions\/([^/]+)$/)?.[1]);
</script>

{#if inviteToken}
  <Invite token={decodeURIComponent(inviteToken)} />
{:else if me === undefined}
  <!-- loading -->
{:else if me === null || route.path === '/login'}
  <Login />
{:else}
  <nav>
    <Link href="/">Up next</Link>
    <Link href="/subscriptions">Subscriptions</Link>
    {#if me.is_admin}<Link href="/admin">Admin</Link>{/if}
    <span class="spacer"></span>
    <button class="link" onclick={signOut}>Sign out</button>
  </nav>
  {#if route.path === '/admin' && me.is_admin}
    <Admin {me} />
  {:else if route.path === '/subscriptions'}
    <Subscriptions />
  {:else if route.path === '/import'}
    {#key route.hash}<Import />{/key}
  {:else if subscriptionId}
    {#key subscriptionId}<SubscriptionDetail id={subscriptionId} />{/key}
  {:else}
    <Stack />
  {/if}
  <PlayerBar />
{/if}
