<script lang="ts" module>
	/** Index `delta` frames away from `index`, wrapping at both ends. */
	export function stepIndex(index: number, delta: number, count: number): number {
		if (count <= 0) return 0;
		return (((index + delta) % count) + count) % count;
	}
</script>

<script lang="ts">
	import type { EpicFrame } from '#lib/api.js';

	// Shows one EPIC frame at a time and, while `playing`, steps through the
	// day's frames so Earth appears to turn. Two stacked <img> layers make the
	// change a cross-fade: the next frame loads into the hidden layer and only
	// becomes visible once it has arrived, so there's never a blank flash.
	let {
		frames,
		cycleSeconds = 8,
		playing = true,
		index = $bindable(0),
		round = true,
		alt = '',
	}: {
		frames: EpicFrame[];
		cycleSeconds?: number;
		playing?: boolean;
		index?: number;
		round?: boolean;
		alt?: string;
	} = $props();

	let layers = $state<[string | null, string | null]>([null, null]);
	let active = $state<0 | 1>(0);
	let pending = $state(false);

	const target = $derived(frames.length ? (frames[Math.min(index, frames.length - 1)]?.image_url ?? null) : null);

	$effect(() => {
		if (index >= frames.length && frames.length) index = 0;
	});

	$effect(() => {
		const url = target;
		if (!url) {
			layers = [null, null];
			pending = false;
			return;
		}
		if (layers[active] === url) return;
		if (!layers[active]) {
			// First frame: show it straight away.
			layers[active] = url;
			return;
		}
		const hidden = active === 0 ? 1 : 0;
		pending = true;
		layers[hidden] = url;
	});

	$effect(() => {
		if (!playing || frames.length < 2) return;
		const timer = setInterval(
			() => {
				if (!pending) index = (index + 1) % frames.length;
			},
			Math.max(1, cycleSeconds) * 1000,
		);
		return () => clearInterval(timer);
	});

	function loaded(layer: 0 | 1) {
		if (layer !== active && layers[layer] === target) {
			active = layer;
			pending = false;
		}
	}

	function failed(layer: 0 | 1) {
		// Stay on the frame we have; the next tick tries the one after.
		if (layer !== active) pending = false;
	}
</script>

<div class="globe" class:round>
	{#each [0, 1] as const as layer (layer)}
		{#if layers[layer]}
			<img
				class="layer"
				class:visible={layer === active}
				src={layers[layer]}
				alt={layer === active ? alt : ''}
				aria-hidden={layer !== active}
				decoding="async"
				onload={() => loaded(layer)}
				onerror={() => failed(layer)}
			/>
		{/if}
	{/each}
</div>

<style>
	.globe {
		position: relative;
		width: 100%;
		height: 100%;
		min-height: 0;
	}

	.layer {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		object-fit: contain;
		opacity: 0;
		transition: opacity 1.2s ease;
	}

	.layer.visible {
		opacity: 1;
	}

	/* EPIC frames are a black square with Earth filling most of it; cropping
	   to a circle just inside Earth's limb drops the black corners. */
	.round .layer {
		clip-path: circle(46% at 50% 50%);
	}

	@media (prefers-reduced-motion: reduce) {
		.layer {
			transition: none;
		}
	}
</style>
