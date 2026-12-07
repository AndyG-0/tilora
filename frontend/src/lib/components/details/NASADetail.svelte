<script lang="ts">
	import { api, type NASAApodDetail } from '#lib/api.js';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { _, locale } from 'svelte-i18n';
	import { get } from 'svelte/store';

	let { data: apod }: { data: NASAApodDetail } = $props();

	const sourceError = $derived(summaryError(apod));
	// Our own copy first (it can't go stale), then NASA's display-size and
	// full-size links. Full size can be a 15 MB PNG, so it's the last resort.
	const imageCandidates = $derived(
		[apod.cached_image ? api.nasaApodImageUrl(apod.cached_image) : null, apod.url, apod.hdurl].filter(
			(url): url is string => !!url,
		),
	);
	// Pictures fetched from the old api.nasa.gov carried an embeddable video
	// URL; the science.nasa.gov feed gives a still and the page that plays it.
	const embedVideo = $derived(apod.media_type === 'video' && !apod.page_url && !!apod.url);
	let failedImages = $state<string[]>([]);
	const imageSrc = $derived(imageCandidates.find((url) => !failedImages.includes(url)) ?? null);
</script>

<h1>{apod.title || $_('nasa_apod.detail.default_title')}</h1>

{#if apod.available}
	<article class="apod">
		<h2>{apod.apod_title}</h2>
		{#if apod.date}
			<p class="date">{apod.date}</p>
		{/if}
		{#if apod.stale && apod.fetched_at}
			<p class="stale-note">
				{$_('nasa_apod.detail.stale_notice', {
					values: { date: new Date(apod.fetched_at).toLocaleString(get(locale) ?? undefined) },
				})}
			</p>
		{/if}
		{#if sourceError}
			<TileError error={sourceError} compact />
		{/if}

		{#if embedVideo}
			<div class="media video">
				<iframe src={apod.url} title={apod.apod_title} allowfullscreen></iframe>
			</div>
		{:else if imageSrc}
			<img
				class="media image"
				src={imageSrc}
				alt={apod.alt || apod.apod_title}
				loading="lazy"
				decoding="async"
				onerror={() => (failedImages = [...failedImages, imageSrc!])}
			/>
		{/if}

		{#if apod.explanation}
			<p class="explanation">{apod.explanation}</p>
		{/if}

		{#if apod.copyright}
			<p class="copyright">© {apod.copyright}</p>
		{/if}

		{#if apod.page_url}
			<p class="source">
				<a href={apod.page_url} target="_blank" rel="noopener noreferrer">
					{apod.media_type === 'video' ? $_('nasa_apod.detail.watch_video') : $_('nasa_apod.detail.read_more')}
				</a>
			</p>
		{/if}
	</article>
{:else if sourceError}
	<TileError error={sourceError} />
{:else}
	<p class="hint">{$_('nasa_apod.detail.unavailable')}</p>
{/if}

<style>
	.apod {
		max-width: 40rem;
	}

	.apod h2 {
		margin: 0 0 0.25rem;
	}

	.date {
		color: var(--color-text-muted);
		font-size: 0.85rem;
		margin: 0 0 1rem;
	}

	.stale-note {
		color: var(--color-text-muted);
		font-size: 0.85rem;
		margin: 0 0 1rem;
	}

	.media {
		width: 100%;
		border-radius: 0.75rem;
		margin-bottom: 1rem;
		display: block;
	}

	.media.image {
		height: auto;
		object-fit: contain;
	}

	.media.video {
		position: relative;
		aspect-ratio: 16 / 9;
		overflow: hidden;
	}

	.media.video iframe {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		border: none;
	}

	.explanation {
		line-height: 1.5;
	}

	.copyright {
		color: var(--color-text-muted);
		font-size: 0.85rem;
	}

	.hint {
		color: var(--color-text-muted);
	}

	.source {
		font-size: 0.9rem;
	}
</style>
