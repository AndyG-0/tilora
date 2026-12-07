<script lang="ts">
	// Plain, legible board text for the Flights tile/detail. Replaces the
	// dot-matrix LedText there: its blurred glow layer drew hairline edges on
	// iOS Safari inside the tile's overflow containers, and the dot font was
	// hard to read at small sizes.
	let { text, color = '#ff8a00', weight = 500 }: { text: string; color?: string; weight?: number } = $props();
</script>

<span class="board-text" style="color: {color}; font-weight: {weight}">{text}</span>

<style>
	.board-text {
		display: block;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		font-family: var(--font-board);
		font-variant-numeric: tabular-nums;
		font-size: inherit;
		letter-spacing: 0.01em;
	}
</style>
