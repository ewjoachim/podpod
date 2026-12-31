<script lang="ts">
  import { m } from '../paraglide/messages.js';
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
  <img class="logo" src={logo} alt="PodPod" />
  <h1>{m.join()}</h1>
  {#if status === 'checking'}
    <p class="muted">{m.checking_invite()}</p>
  {:else if status === 'invalid'}
    <p class="notice error">{m.invite_invalid()}</p>
  {:else}
    {#if note}<p class="muted">{m.invite_note({ note })}</p>{/if}
    <p>{m.sign_in_to_join()}</p>
    <SignInButtons invite={token} />
  {/if}
</main>
