<script lang="ts">
  import { m } from '../paraglide/messages.js';
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';

  let { title, back }: { title: string; back: string } = $props();
</script>

<header class="row page-title">
  <Link href={back} class="icon" label={m.back()}><Icon name="back" size={24} /></Link>
  <h1>{title}</h1>
</header>
