<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type EpicEarthSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import EpicGlobe from '#lib/components/space/EpicGlobe.svelte';
	import { fetchFailure, summaryError, type TileErrorInfo } from '#lib/tileErrors.js';
	import { _, locale } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<EpicEarthSummary | null>(null);
	let loadError = $state<TileErrorInfo | null>(null);
	let index = $state(0);
	const sourceError = $derived(summaryError(summary));
	const frames = $derived(summary?.images ?? []);
	const frame = $derived(frames[index] ?? frames[0] ?? null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<EpicEarthSummary>(widgetId);
			loadError = null;
		} catch (err) {
			// keep showing the last known value on a failed poll
			if (!summary) loadError = fetchFailure(err);
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	function taken(iso: string): string {
		return new Date(iso).toLocaleString($locale ?? undefined, {
			month: 'short',
			day: 'numeric',
			hour: 'numeric',
			minute: '2-digit',
			timeZone: 'UTC',
			timeZoneName: 'short',
		});
	}
</script>

<TileCard {widgetId}>
	<div class="widget">
		{#if summary && sourceError && !frames.length}
			<TileError error={sourceError} />
		{:else if !summary && loadError}
			<TileError error={loadError} />
		{:else if frames.length}
			<div class="globe-wrap">
				<EpicGlobe {frames} cycleSeconds={summary?.cycle_seconds ?? 8} bind:index alt={$_('epic_earth.tile.alt')} />
			</div>
			{#if frame}
				<div class="caption">
					<span>{taken(frame.time)}</span>
					{#if frame.lat != null && frame.lon != null}
						<span class="coords tile-more-w">
							{$_('epic_earth.tile.centered_on', {
								values: { lat: frame.lat.toFixed(0), lon: frame.lon.toFixed(0) },
							})}
						</span>
					{/if}
				</div>
			{/if}
		{:else if summary}
			<div class="empty">{$_('epic_earth.tile.no_images')}</div>
		{:else}
			<div class="empty">{$_('common.loading')}</div>
		{/if}
	</div>
</TileCard>

<style>
	.widget {
		display: flex;
		flex-direction: column;
		height: 100%;
		min-height: 0;
	}

	.globe-wrap {
		flex: 1;
		min-height: 0;
	}

	.caption {
		flex-shrink: 0;
		display: flex;
		justify-content: center;
		gap: 0.5rem;
		font-size: 0.75rem;
		color: var(--color-text-muted);
		padding-top: 0.25rem;
		white-space: nowrap;
		overflow: hidden;
	}

	.empty {
		color: var(--color-text-muted);
	}
</style>
