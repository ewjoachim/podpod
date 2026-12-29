<script lang="ts">
  import logo from '../lib/logo.svg';
  import SignInButtons from '../lib/SignInButtons.svelte';
  import { route } from '../lib/router.svelte';

  const messages: Record<string, string> = {
    invite_required: "This account isn't registered here. You need an invite link to join.",
    invite_invalid: 'This invite link has expired, was revoked, or was already used.',
    account_disabled: 'This account has been disabled.',
    login_failed: 'Sign-in failed. Please try again.',
    unknown_provider: 'Unknown sign-in provider.',
  };
  let error = $derived(new URLSearchParams(route.search).get('error'));
</script>

<main class="narrow">
  <img class="logo" src={logo} alt="podpod" />
  {#if error}
    <p class="notice error">{messages[error] ?? messages.login_failed}</p>
  {/if}
  <SignInButtons />
</main>
