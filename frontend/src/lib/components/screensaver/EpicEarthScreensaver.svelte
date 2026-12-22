<script lang="ts">
	import type { EpicEarthSummary } from '#lib/api.js';
	import EpicGlobe, { stepIndex } from '#lib/components/space/EpicGlobe.svelte';
	import { _, locale } from 'svelte-i18n';

	let { data }: { data: EpicEarthSummary } = $props();

	let index = $state(0);
	let playing = $state(true);
	const frames = $derived(data?.images ?? []);
	const frame = $derived(frames[index] ?? null);

	// Stepping by hand pauses the loop so the chosen frame stays put. The
	// buttons are screensaver controls, so tapping them doesn't dismiss it.
	function step(delta: number) {
		playing = false;
		index = stepIndex(index, delta, frames.length);
	}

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
			<EpicGlobe
				{frames}
				cycleSeconds={Math.min(data.cycle_seconds, 4)}
				{playing}
				bind:index
				alt={$_('epic_earth.tile.alt')}
			/>
		</div>
		<div class="footer">
			{#if frames.length > 1}
				<div class="controls">
					<button
						class="control"
						data-screensaver-control
						onclick={() => step(-1)}
						aria-label={$_('epic_earth.detail.previous')}
					>
						‹
					</button>
					<button
						class="control play"
						data-screensaver-control
						onclick={() => (playing = !playing)}
						aria-label={playing ? $_('epic_earth.detail.pause') : $_('epic_earth.detail.play')}
					>
						{playing ? '❚❚' : '▶'}
					</button>
					<button
						class="control"
						data-screensaver-control
						onclick={() => step(1)}
						aria-label={$_('epic_earth.detail.next')}
					>
						›
					</button>
				</div>
			{/if}
			{#if frame}
				<p class="caption">
					{taken(frame.time)} UTC · NASA EPIC / DSCOVR
					{#if frames.length > 1}<span class="count">· {index + 1} / {frames.length}</span>{/if}
				</p>
			{/if}
		</div>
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

	.footer {
		flex-shrink: 0;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 0.75rem;
		margin-top: 1rem;
	}

	.controls {
		display: flex;
		align-items: center;
		gap: 1.25rem;
	}

	/* Large, quiet touch targets: readable on a wall display without pulling
	   attention from the globe. */
	.control {
		width: 3.5rem;
		height: 3.5rem;
		border-radius: 50%;
		border: 1px solid rgba(255, 255, 255, 0.25);
		background: rgba(255, 255, 255, 0.08);
		color: #e6e9ef;
		font-size: 2rem;
		line-height: 1;
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		transition: background 0.15s ease;
	}

	.control.play {
		font-size: 1.1rem;
	}

	.control:active {
		background: rgba(255, 255, 255, 0.2);
	}

	.control:focus-visible {
		outline: 2px solid #5b8dfa;
		outline-offset: 2px;
	}

	.caption {
		margin: 0;
		color: #b8bec8;
		font-size: 1.1rem;
	}

	.count {
		font-variant-numeric: tabular-nums;
	}
</style>
