<script lang="ts">
	import type { EpicEarthSummary } from '#lib/api.js';
	import EpicGlobe from '#lib/components/space/EpicGlobe.svelte';
	import { _, locale } from 'svelte-i18n';

	let { data }: { data: EpicEarthSummary } = $props();

	let index = $state(0);
	const frames = $derived(data?.images ?? []);
	const frame = $derived(frames[index] ?? null);

	function taken(iso: string): string {
		return new Date(iso).toLocaleString($locale ?? undefined, {
			dateStyle: 'long',
			timeStyle: 'short',
			timeZone: 'UTC',
		});
	}
</script>

<div class="stage">
	{#if frames.length}
		<div class="globe">
			<EpicGlobe {frames} cycleSeconds={Math.min(data.cycle_seconds, 4)} bind:index alt={$_('epic_earth.tile.alt')} />
		</div>
		{#if frame}
			<p class="caption">{taken(frame.time)} UTC · NASA EPIC / DSCOVR</p>
		{/if}
	{:else}
		<p class="caption">{$_('epic_earth.tile.no_images')}</p>
	{/if}
</div>

<style>
	.stage {
		height: 100%;
		width: 100%;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		background: #000;
		padding: 2rem;
		box-sizing: border-box;
	}

	.globe {
		flex: 1;
		min-height: 0;
		width: 100%;
	}

	.caption {
		margin: 1rem 0 0;
		color: #b8bec8;
		font-size: 1.1rem;
	}
</style>
