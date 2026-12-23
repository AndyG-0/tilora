<script lang="ts" module>
	/** Innermost and outermost distances drawn, in lunar distances (LD). */
	export const RADAR_MIN_LD = 0.1;
	export const RADAR_MAX_LD = 100;
	/** Asteroids inside this distance are flagged as close (amber). */
	export const CLOSE_LD = 5;

	const VIEW = 200;
	const CENTER = VIEW / 2;
	const EARTH_R = 7;
	const OUTER_R = 94;

	/** Radius for a distance: log scale, so 0.1, 1, 10 and 100 LD are evenly spaced. */
	export function radarRadius(lunar: number): number {
		const clamped = Math.min(RADAR_MAX_LD, Math.max(RADAR_MIN_LD, lunar));
		const span = Math.log10(RADAR_MAX_LD) - Math.log10(RADAR_MIN_LD);
		const t = (Math.log10(clamped) - Math.log10(RADAR_MIN_LD)) / span;
		return EARTH_R + t * (OUTER_R - EARTH_R);
	}

	/** Smallest and largest dot radius, in viewBox units. */
	export const DOT_MIN_R = 1.5;
	export const DOT_MAX_R = 9;

	/**
	 * Dot radius from the estimated diameter: bigger rocks are bigger dots.
	 * Log scale (10 m ≈ 1.5, 100 m ≈ 4, 1 km ≈ 6.5), so a 1 km rock stands out
	 * from the usual 20–200 m ones without swamping the dial.
	 */
	export function dotRadius(diameterMeters: number | null): number {
		if (!diameterMeters || diameterMeters <= 0) return 2.5;
		return Math.min(DOT_MAX_R, Math.max(DOT_MIN_R, DOT_MIN_R + (Math.log10(diameterMeters) - 1) * 2.5));
	}

	/** Sample sizes shown in the size key. */
	export const SIZE_KEY_METERS = [10, 100, 1000];
</script>

<script lang="ts">
	import type { Asteroid } from '#lib/api.js';
	import { _, locale } from 'svelte-i18n';

	let {
		asteroids,
		showCaption = true,
		showSizeKey = true,
		interactive = true,
		selectedId = $bindable(null),
	}: {
		asteroids: Asteroid[];
		showCaption?: boolean;
		showSizeKey?: boolean;
		interactive?: boolean;
		/** Id of the picked asteroid; bind it to highlight the same rock in a table. */
		selectedId?: string | null;
	} = $props();

	// NeoWs gives a distance but not a direction, so dots are spread evenly
	// around the dial in date order: the angle shows *when*, not *where*.
	const dots = $derived.by(() => {
		const ordered = [...asteroids].sort((a, b) => (a.close_approach_at ?? '').localeCompare(b.close_approach_at ?? ''));
		return ordered.map((asteroid, i) => {
			const angle = -Math.PI / 2 + (i * 2 * Math.PI) / Math.max(1, ordered.length);
			const r = radarRadius(asteroid.miss_lunar);
			return {
				asteroid,
				x: CENTER + r * Math.cos(angle),
				y: CENTER + r * Math.sin(angle),
				size: dotRadius(asteroid.diameter_m_max),
				tone: asteroid.hazardous ? 'hazardous' : asteroid.miss_lunar < CLOSE_LD ? 'close' : 'far',
			};
		});
	});

	const rings = [
		{ ld: 1, label: () => $_('space_watch.radar.moon') },
		{ ld: 10, label: () => '10 LD' },
		{ ld: 50, label: () => '50 LD' },
	];

	// The picked dot is drawn last so a bigger neighbour can't cover it.
	const drawOrder = $derived([
		...dots.filter((d) => d.asteroid.id !== selectedId),
		...dots.filter((d) => d.asteroid.id === selectedId),
	]);
	const selected = $derived(dots.find((d) => d.asteroid.id === selectedId)?.asteroid ?? null);

	function when(iso: string | null): string {
		if (!iso) return '';
		return new Date(iso).toLocaleString($locale ?? undefined, {
			weekday: 'short',
			hour: 'numeric',
			minute: '2-digit',
		});
	}

	function size(a: Asteroid): string {
		if (a.diameter_m_min == null || a.diameter_m_max == null) return '';
		return `${Math.round(a.diameter_m_min)}–${Math.round(a.diameter_m_max)} m`;
	}

	function describe(a: Asteroid): string {
		return [a.name, when(a.close_approach_at), `${a.miss_lunar.toFixed(1)} LD`, size(a)].filter(Boolean).join(' · ');
	}

	function toggle(id: string) {
		selectedId = selectedId === id ? null : id;
	}
</script>

<figure class="radar">
	<svg
		viewBox="0 0 {VIEW} {VIEW}"
		role="img"
		aria-label={$_('space_watch.radar.label', { values: { count: asteroids.length } })}
	>
		{#each rings as ring (ring.ld)}
			{@const r = radarRadius(ring.ld)}
			<circle class="ring" class:moon={ring.ld === 1} cx={CENTER} cy={CENTER} {r} />
			<text class="ring-label" x={CENTER + 2} y={CENTER - r - 1.5}>{ring.label()}</text>
		{/each}
		<circle class="earth" cx={CENTER} cy={CENTER} r={EARTH_R} />
		<text class="earth-label" x={CENTER} y={CENTER + 2.5}>⊕</text>

		{#each dots as dot (dot.asteroid.id)}
			<line class="spoke {dot.tone}" x1={CENTER} y1={CENTER} x2={dot.x} y2={dot.y} />
		{/each}
		{#each drawOrder as dot (dot.asteroid.id)}
			{#if interactive}
				<circle
					class="dot {dot.tone}"
					class:selected={dot.asteroid.id === selectedId}
					cx={dot.x}
					cy={dot.y}
					r={dot.size}
					role="button"
					tabindex="0"
					data-screensaver-control
					aria-label={describe(dot.asteroid)}
					onclick={() => toggle(dot.asteroid.id)}
					onkeydown={(e) => {
						if (e.key === 'Enter' || e.key === ' ') {
							e.preventDefault();
							toggle(dot.asteroid.id);
						}
					}}
				>
					<title>{describe(dot.asteroid)}</title>
				</circle>
			{:else}
				<circle class="dot {dot.tone}" cx={dot.x} cy={dot.y} r={dot.size}>
					<title>{describe(dot.asteroid)}</title>
				</circle>
			{/if}
		{/each}
	</svg>
	{#if showSizeKey}
		<div class="size-key" aria-hidden="true">
			<span class="key-label">{$_('space_watch.radar.size_key')}</span>
			{#each SIZE_KEY_METERS as meters (meters)}
				{@const r = dotRadius(meters)}
				<span class="key-item">
					<svg class="key-dot" viewBox="0 0 {DOT_MAX_R * 2} {DOT_MAX_R * 2}">
						<circle cx={DOT_MAX_R} cy={DOT_MAX_R} {r} />
					</svg>
					{meters >= 1000 ? `${meters / 1000} km` : `${meters} m`}
				</span>
			{/each}
		</div>
	{/if}
	{#if showCaption}
		<figcaption>
			{#if selected}
				<span class="picked">{describe(selected)}</span>
			{:else}
				{$_('space_watch.radar.caption')}
			{/if}
		</figcaption>
	{/if}
</figure>

<style>
	.radar {
		margin: 0;
		display: flex;
		flex-direction: column;
		align-items: center;
		min-height: 0;
		height: 100%;
	}

	svg {
		flex: 1;
		min-height: 0;
		width: 100%;
		max-height: 100%;
		overflow: visible;
	}

	.ring {
		fill: none;
		stroke: var(--color-border);
		stroke-width: 0.6;
		stroke-dasharray: 2 2;
	}

	.ring.moon {
		stroke: var(--color-text-muted);
		stroke-dasharray: none;
	}

	.ring-label {
		font-size: 6px;
		fill: var(--color-text-muted);
	}

	.earth {
		fill: var(--color-info, #3b82f6);
		opacity: 0.85;
	}

	.earth-label {
		font-size: 7px;
		text-anchor: middle;
		fill: var(--color-on-accent, #fff);
	}

	.spoke {
		stroke: var(--color-border);
		stroke-width: 0.4;
		opacity: 0.6;
	}

	.dot {
		fill: var(--color-text-muted);
		stroke: var(--color-surface);
		stroke-width: 0.6;
		cursor: pointer;
		transition: r 0.15s ease;
	}

	.dot.close {
		fill: var(--color-warning);
	}

	.dot.hazardous {
		fill: var(--color-error);
		animation: pulse 2.4s ease-in-out infinite;
	}

	.dot.selected,
	.dot:focus-visible {
		stroke: var(--color-text);
		stroke-width: 1.2;
		outline: none;
	}

	.size-key {
		flex-shrink: 0;
		display: flex;
		align-items: center;
		gap: 0.75rem;
		margin-top: 0.25rem;
		font-size: 0.7rem;
		color: var(--color-text-muted);
	}

	.key-item {
		display: inline-flex;
		align-items: center;
		gap: 0.25rem;
	}

	/* Every key dot shares one viewBox (the largest dot's), so the three
	   samples keep the same proportions to each other as the dots on the dial. */
	.key-dot {
		flex: none;
		width: 1.4em;
		height: 1.4em;
		overflow: visible;
	}

	.key-dot circle {
		fill: var(--color-text-muted);
	}

	figcaption {
		flex-shrink: 0;
		font-size: 0.7rem;
		color: var(--color-text-muted);
		text-align: center;
		margin-top: 0.25rem;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		max-width: 100%;
	}

	.picked {
		color: var(--color-text);
	}

	@keyframes pulse {
		0%,
		100% {
			opacity: 1;
		}
		50% {
			opacity: 0.45;
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.dot.hazardous {
			animation: none;
		}

		.dot {
			transition: none;
		}
	}
</style>
