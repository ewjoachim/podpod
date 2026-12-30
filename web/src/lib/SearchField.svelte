<script lang="ts">
  import Icon from './Icon.svelte';
  import { navigate } from './router.svelte';

  let { value = '' }: { value?: string } = $props();

  function submit(event: SubmitEvent & { currentTarget: HTMLFormElement }): void {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get('q')).trim();
    navigate(`/subscriptions/add?q=${encodeURIComponent(query)}`);
  }
</script>

<form class="search" role="search" onsubmit={submit}>
  <Icon name="search" size={20} />
  <input
    name="q"
    type="search"
    enterkeyhint="search"
    placeholder="Podcast name or feed address"
    aria-label="Podcast name or feed address"
    autocapitalize="off"
    required
    minlength="2"
    {value}
  />
</form>
