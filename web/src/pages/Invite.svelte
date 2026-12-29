<script lang="ts">
  import logo from '../lib/logo.svg';
  import { api } from '../lib/api';
  import SignInButtons from '../lib/SignInButtons.svelte';

  let { token }: { token: string } = $props();
  let status: 'checking' | 'valid' | 'invalid' = $state('checking');
  let note: string | null | undefined = $state();

  $effect(() => {
    api.GET('/api/invites/{token}', { params: { path: { token } } }).then(({ data }) => {
      status = data?.valid ? 'valid' : 'invalid';
      note = data?.note;
    });
  });
</script>

<main class="narrow">
  <img class="logo" src={logo} alt="podpod" />
  <h1>Join podpod</h1>
  {#if status === 'checking'}
    <p class="muted">Checking your invite…</p>
  {:else if status === 'invalid'}
    <p class="notice error">This invite link has expired, was revoked, or was already used.</p>
  {:else}
    {#if note}<p class="muted">Invite: {note}</p>{/if}
    <p>Sign in to create your account. The link works once.</p>
    <SignInButtons invite={token} />
  {/if}
</main>
