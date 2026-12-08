<script lang="ts">
	import { api, type NASAApodDetail } from '#lib/api.js';
	import { _ } from 'svelte-i18n';

	let { data }: { data: NASAApodDetail } = $props();

	// Same order as NASATile: our own cached copy first (NASA's links move),
	// then NASA's full-resolution, standard and thumbnail URLs. On video days
	// `url` is the player page, not an image, so it's skipped there.
	const isImage = $derived(data?.media_type !== 'video');
	const imageCandidates = $derived(
		[
			data?.cached_image ? api.nasaApodImageUrl(data.cached_image) : null,
			isImage ? data?.hdurl : null,
			isImage ? data?.url : null,
			data?.thumbnail_url,
		].filter((url): url is string => !!url),
	);
	let failedImages = $state<string[]>([]);
	const imageSrc = $derived(imageCandidates.find((url) => !failedImages.includes(url)) ?? null);
	const title = $derived(data?.apod_title || $_('nasa_apod.detail.default_title'));
</script>

<div class="stage">
	{#if data?.available && imageSrc}
		<img
			class="image"
			src={imageSrc}
			alt={data.alt ?? title}
			decoding="async"
			onerror={() => (failedImages = [...failedImages, imageSrc!])}
		/>
		<div class="caption">
			<div class="apod-title">{title}</div>
			<div class="meta">
				{#if data.date}<span>{data.date}</span>{/if}
				{#if data.copyright}<span>© {data.copyright}</span>{/if}
				<span>NASA APOD</span>
			</div>
		</div>
	{:else}
		<div class="empty">
			{#if data?.apod_title}<div class="apod-title">{data.apod_title}</div>{/if}
			<p>{$_('nasa_apod.tile.unavailable')}</p>
		</div>
	{/if}
</div>

<style>
	.stage {
		position: relative;
		height: 100%;
		width: 100%;
		background: #000;
		overflow: hidden;
	}

	.image {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		object-fit: contain;
	}

	.caption {
		position: absolute;
		left: 0;
		right: 0;
		bottom: 0;
		padding: 3rem 2.5rem 1.75rem;
		background: linear-gradient(transparent, rgba(0, 0, 0, 0.8));
		color: #fff;
	}

	.apod-title {
		font-size: 2rem;
		font-weight: 600;
	}

	.meta {
		display: flex;
		gap: 1.25rem;
		margin-top: 0.35rem;
		font-size: 1.05rem;
		color: #c8cdd5;
	}

	.empty {
		height: 100%;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		color: #b8bec8;
		font-size: 1.25rem;
		text-align: center;
		padding: 2rem;
	}

	.empty .apod-title {
		color: #fff;
	}
</style>
