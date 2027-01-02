<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api } from '#lib/api.js';
	import type { NASAApodSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { _ } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<NASAApodSummary | null>(null);
	const sourceError = $derived(summaryError(summary));

	// Our own copy first: NASA's links move (old apod.nasa.gov image URLs now
	// redirect to a web page), and a broken one falls through to the next.
	const imageCandidates = $derived(
		[summary?.cached_image ? api.nasaApodImageUrl(summary.cached_image) : null, summary?.thumbnail_url].filter(
			(url): url is string => !!url,
		),
	);
	let failedImages = $state<string[]>([]);
	const imageSrc = $derived(imageCandidates.find((url) => !failedImages.includes(url)) ?? null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<NASAApodSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);
</script>

<TileCard {widgetId}>
	{#if summary?.available}
		<div class="frame">
			{#if imageSrc}
				<div class="image-wrap">
					<img
						class="image"
						src={imageSrc}
						alt=""
						loading="lazy"
						decoding="async"
						onerror={() => (failedImages = [...failedImages, imageSrc!])}
					/>
				</div>
			{/if}
			<div class="info">
				<div class="apod-title">{summary.apod_title}</div>
				{#if summary.date}
					<div class="date">{summary.date}</div>
				{/if}
				{#if summary.stale}
					<div class="stale-badge" title={sourceError?.message}>{$_('nasa_apod.tile.stale_badge')}</div>
				{/if}
				{#if sourceError && !imageSrc}
					<TileError error={sourceError} />
				{/if}
			</div>
		</div>
	{:else if summary && sourceError}
		<TileError error={sourceError} />
	{:else if summary}
		<div class="empty">{$_('nasa_apod.tile.unavailable')}</div>
	{:else}
		<div class="empty">{$_('common.loading')}</div>
	{/if}
</TileCard>

<style>
	.frame {
		position: relative;
		width: 100%;
		height: 100%;
		display: flex;
		flex-direction: column;
		overflow: hidden;
	}

	.image-wrap {
		flex: 1;
		min-height: 0;
		position: relative;
	}

	.image {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		object-fit: cover;
		border-radius: 0.75rem;
		display: block;
	}

	.info {
		flex-shrink: 0;
		padding-top: 0.5rem;
	}

	.apod-title {
		font-size: 0.95rem;
		font-weight: 600;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.date {
		font-size: 0.8rem;
		color: var(--color-text-muted);
	}

	.stale-badge {
		font-size: 0.7rem;
		color: var(--color-text-muted);
	}

	.empty {
		color: var(--color-text-muted);
	}
</style>
