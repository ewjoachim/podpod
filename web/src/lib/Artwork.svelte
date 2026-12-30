<script lang="ts">
  let { url, size }: { url: string | null | undefined; size: number } = $props();
</script>

{#if url}
  <img class="artwork" src={url} alt="" width={size} height={size} loading="lazy" referrerpolicy="no-referrer" />
{:else}
  <span class="artwork" style:width="{size}px" style:height="{size}px"></span>
{/if}
