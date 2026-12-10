<script lang="ts">
	import type { EpicEarthSummary } from '#lib/api.js';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import EpicGlobe, { stepIndex } from '#lib/components/space/EpicGlobe.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { _, locale } from 'svelte-i18n';

	let { data }: { data: EpicEarthSummary } = $props();

	const sourceError = $derived(summaryError(data));
	let index = $state(0);
	let playing = $state(true);
	const frame = $derived(data.images[index] ?? null);

	// Stepping by hand pauses the loop so the chosen frame stays put.
	function step(delta: number) {
		playing = false;
		index = stepIndex(index, delta, data.images.length);
	}

	function taken(iso: string): string {
		return new Date(iso).toLocaleString($locale ?? undefined, {
			dateStyle: 'medium',
			timeStyle: 'short',
			timeZone: 'UTC',
		});
	}
</script>

<h1>{data.title || $_('epic_earth.tile.title')}</h1>

{#if sourceError}
	<TileError error={sourceError} />
{:else if data.images.length}
	<div class="viewer">
		<EpicGlobe
			frames={data.images}
			cycleSeconds={data.cycle_seconds}
			{playing}
			bind:index
			round={false}
			alt={frame?.caption ?? ''}
		/>
	</div>

	<div class="controls">
		<button class="step" onclick={() => step(-1)} aria-label={$_('epic_earth.detail.previous')}>‹</button>
		<button class="play" onclick={() => (playing = !playing)}>
			{playing ? $_('epic_earth.detail.pause') : $_('epic_earth.detail.play')}
		</button>
		<button class="step" onclick={() => step(1)} aria-label={$_('epic_earth.detail.next')}>›</button>
		<input
			type="range"
			min="0"
			max={data.images.length - 1}
			step="1"
			bind:value={index}
			oninput={() => (playing = false)}
			aria-label={$_('epic_earth.detail.scrub')}
		/>
		<span class="count">{index + 1} / {data.images.length}</span>
	</div>

	{#if frame}
		<p class="meta">
			<strong>{taken(frame.time)} UTC</strong>
			{#if frame.lat != null && frame.lon != null}
				· {$_('epic_earth.tile.centered_on', { values: { lat: frame.lat.toFixed(1), lon: frame.lon.toFixed(1) } })}
			{/if}
		</p>
		{#if frame.caption}<p class="muted">{frame.caption}</p>{/if}
		<p class="muted">
			{$_('epic_earth.detail.about')}
			<a href={frame.image_url} target="_blank" rel="noopener noreferrer">{$_('epic_earth.detail.full_image')}</a>
		</p>
	{/if}
{:else}
	<p class="muted">{$_('epic_earth.tile.no_images')}</p>
{/if}

<style>
	.viewer {
		height: min(70vh, 40rem);
		background: #000;
		border-radius: 0.75rem;
		overflow: hidden;
	}

	.controls {
		display: flex;
		align-items: center;
		gap: 0.75rem;
		margin: 0.75rem 0;
	}

	.step {
		font-size: 1.25rem;
		line-height: 1;
		min-width: 2.25rem;
	}

	.controls input {
		flex: 1;
	}

	.count {
		font-variant-numeric: tabular-nums;
		color: var(--color-text-muted);
	}

	.meta {
		margin: 0 0 0.35rem;
	}

	.muted {
		color: var(--color-text-muted);
		font-size: 0.9rem;
	}
</style>
