<script lang="ts">
	import { segmentsToHtml, type FormattedSegment } from '#lib/discordMarkdown.js';

	let {
		lines,
		fontFamily,
		fontScale = 1,
		speed = 1,
	}: { lines: FormattedSegment[][]; fontFamily?: string; fontScale?: number; speed?: number } = $props();

	// A fixed animation-duration paired with a track whose width scales with
	// content length makes longer content visibly speed up to cover more
	// distance in the same time. Deriving the duration from the measured
	// width keeps the crawl speed constant regardless of message length.
	// `speed` is the user's multiplier on top of this base rate.
	const BASE_PX_PER_SECOND = 135;

	const SEPARATOR = '&nbsp;&nbsp;&nbsp;•&nbsp;&nbsp;&nbsp;';
	const joinedHtml = $derived(lines.map((line) => segmentsToHtml(line)).join(SEPARATOR) + SEPARATOR);
	let copyWidth = $state(0);
	const durationSeconds = $derived(copyWidth / (BASE_PX_PER_SECOND * speed));
</script>

<div class="viewport">
	<div
		class="track"
		style="animation-duration: {durationSeconds}s;"
		style:--screensaver-font-family={fontFamily}
		style:--screensaver-font-scale={fontScale}
	>
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- segmentsToHtml only emits a hardcoded inline-tag set around escaped text, no raw markup passes through. -->
		<span bind:clientWidth={copyWidth}>{@html joinedHtml}</span>
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- segmentsToHtml only emits a hardcoded inline-tag set around escaped text, no raw markup passes through. -->
		<span aria-hidden="true">{@html joinedHtml}</span>
	</div>
</div>

<style>
	.viewport {
		height: 100%;
		display: flex;
		align-items: center;
		overflow: hidden;
		white-space: nowrap;
	}

	.track {
		display: inline-flex;
		animation-name: marquee-scroll;
		animation-timing-function: linear;
		animation-iteration-count: infinite;
		font-family: var(--screensaver-font-family, inherit);
		font-size: calc(clamp(2rem, 5vw, 4rem) * var(--screensaver-font-scale, 1));
		font-weight: 600;
	}

	.track :global(strong) {
		font-weight: 900;
	}

	.track :global(em) {
		font-style: italic;
	}

	.track :global(u) {
		text-decoration: underline;
	}

	.track :global(s) {
		text-decoration: line-through;
	}

	.track :global(code) {
		font-family: inherit;
		background: rgba(255, 255, 255, 0.15);
		border-radius: 0.2em;
		padding: 0 0.2em;
	}

	.track :global(.md-link) {
		text-decoration: underline dotted;
	}

	@keyframes marquee-scroll {
		from {
			transform: translateX(0%);
		}
		to {
			transform: translateX(-50%);
		}
	}
</style>
