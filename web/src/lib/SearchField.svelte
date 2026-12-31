<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Icon from './Icon.svelte';
  import { podcastPath } from './podcasts';
  import { navigate } from './router.svelte';

  let { value = '' }: { value?: string } = $props();

  function submit(event: SubmitEvent & { currentTarget: HTMLFormElement }): void {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get('q')).trim();
    const isAddress = /^\S+[.:/]\S+$/.test(query);
    navigate(isAddress ? podcastPath(query, '') : `/subscriptions/add?q=${encodeURIComponent(query)}`);
  }
</script>

<form class="search" role="search" onsubmit={submit}>
  <Icon name="search" size={20} />
  <input
    name="q"
    type="search"
    enterkeyhint="search"
    placeholder={m.search_label()}
    aria-label={m.search_label()}
    autocapitalize="off"
    required
    minlength="2"
    {value}
  />
</form>
