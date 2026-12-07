<script lang="ts">
	import { _ } from 'svelte-i18n';

	// adsb.lol's data is licensed ODbL 1.0, which asks that anywhere the data
	// is shown it is credited to its source with the licence named. `linked`
	// is off inside clickable tiles, where a nested link would fight the tile.
	let { linked = false }: { linked?: boolean } = $props();

	const SOURCE = '@@source@@';
	const LICENSE = '@@license@@';
	const parts = $derived(
		$_('flights.credit', { values: { source: SOURCE, license: LICENSE } }).split(/(@@source@@|@@license@@)/),
	);
</script>

<span class="credit">
	{#each parts as part, i (i)}
		{#if part === SOURCE}
			{#if linked}<a href="https://www.adsb.lol/" target="_blank" rel="noopener noreferrer">
					adsb.lol
				</a>{:else}adsb.lol{/if}
		{:else if part === LICENSE}
			{#if linked}<a href="https://opendatacommons.org/licenses/odbl/1-0/" target="_blank" rel="noopener noreferrer">
					ODbL 1.0
				</a>{:else}ODbL 1.0{/if}
		{:else}{part}{/if}
	{/each}
</span>

<style>
	.credit {
		font-size: 0.7rem;
		color: var(--color-text-muted, #888);
		opacity: 0.8;
	}

	a {
		color: inherit;
	}
</style>
