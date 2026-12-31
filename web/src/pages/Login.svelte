<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import logo from '../lib/logo.svg';
  import SignInButtons from '../lib/SignInButtons.svelte';
  import { route } from '../lib/router.svelte';

  const messages: Record<string, string> = {
    invite_required: m.invite_required(),
    invite_invalid: m.invite_invalid(),
    account_disabled: m.account_disabled(),
    login_failed: m.login_failed(),
    unknown_provider: m.unknown_provider(),
  };
  let error = $derived(new URLSearchParams(route.search).get('error'));
</script>

<main class="narrow">
  <img class="logo" src={logo} alt="PodPod" />
  {#if error}
    <p class="notice error">{messages[error] ?? messages.login_failed}</p>
  {/if}
  <SignInButtons />
</main>
