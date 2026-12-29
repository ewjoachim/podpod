<script lang="ts">
  import { api, type Provider } from './api';

  let { invite }: { invite?: string } = $props();
  let providers: Provider[] = $state([]);

  $effect(() => {
    api.GET('/api/auth/providers').then(({ data }) => (providers = data ?? []));
  });

  function href(name: string): string {
    const query = invite ? `?invite=${encodeURIComponent(invite)}` : '';
    return `/auth/login/${encodeURIComponent(name)}${query}`;
  }
</script>

<div class="stack-v">
  {#each providers as provider (provider.name)}
    <!-- A full page navigation: the provider's sign-in page is on another origin. -->
    <a class="button primary" href={href(provider.name)}>Sign in with {provider.label}</a>
  {:else}
    <p class="muted">No sign-in provider is configured on this server.</p>
  {/each}
</div>
