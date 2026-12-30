<script lang="ts">
  import Icon from './Icon.svelte';
  import Link from './Link.svelte';

  let { title, back }: { title: string; back: string } = $props();
</script>

<header class="row page-title">
  <Link href={back} class="icon" label="Back"><Icon name="back" size={24} /></Link>
  <h1>{title}</h1>
</header>
