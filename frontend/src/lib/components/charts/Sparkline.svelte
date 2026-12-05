<script lang="ts">
	/** A tiny decorative trend line. Values are drawn left (oldest) to right
	 *  (newest), scaled to the series' own min/max. */
	let { values, color = 'var(--color-accent)', label }: { values: number[]; color?: string; label: string } = $props();

	const WIDTH = 100;
	const HEIGHT = 24;
	const PAD = 2;

	const points = $derived.by(() => {
		if (values.length < 2) return '';
		const min = Math.min(...values);
		const max = Math.max(...values);
		const span = max - min || 1;
		const step = WIDTH / (values.length - 1);
		return values
			.map((v, i) => `${(i * step).toFixed(2)},${(HEIGHT - PAD - ((v - min) / span) * (HEIGHT - PAD * 2)).toFixed(2)}`)
			.join(' ');
	});
</script>

{#if points}
	<svg class="sparkline" viewBox="0 0 {WIDTH} {HEIGHT}" preserveAspectRatio="none" role="img" aria-label={label}>
		<polyline {points} fill="none" stroke={color} stroke-width="1.5" vector-effect="non-scaling-stroke" />
	</svg>
{/if}

<style>
	.sparkline {
		display: block;
		width: 100%;
		height: 100%;
	}
</style>
