<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import type { Me } from './api';
  import Link from './Link.svelte';
  import logo from './logo.svg';
  import PlayerCard from './PlayerCard.svelte';
  import { upFirst } from './player.svelte';
  import { signOut, version } from './session';

  let { me, page }: { me: Me; page: string } = $props();

  let episode = $derived(upFirst());
</script>

<aside class="side">
  <Link href="/" class="row brand"><img src={logo} alt="" width="40" height="40" /> PodPod</Link>
  <nav>
    <Link href="/" current={page === 'stack'}>{m.up_next()}</Link>
    <Link href="/subscriptions" current={page !== 'stack' && page !== 'admin'}>{m.podcasts()}</Link>
  </nav>
  {#if episode}<PlayerCard {episode} />{/if}
  <p class="row small links">
    {#if me.is_admin}<Link href="/admin" current={page === 'admin'}>Admin</Link>{/if}
    <button class="link" onclick={signOut}>{m.sign_out()}</button>
    <span class="version">{version}</span>
  </p>
</aside>
