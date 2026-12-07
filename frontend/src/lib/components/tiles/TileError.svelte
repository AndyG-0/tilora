<script lang="ts">
	import { _ } from 'svelte-i18n';
	import type { TileErrorInfo } from '#lib/tileErrors.js';

	// A tile/detail view's "why is this empty?" message: a translated headline
	// for the error code plus the backend's specific reason underneath.
	let { error, compact = false }: { error: TileErrorInfo; compact?: boolean } = $props();

	const headline = $derived($_(`common.tile_error.${error.code}`));
</script>

<div class="tile-error" class:compact role="status" title={error.message ?? headline}>
	<span class="headline">⚠ {headline}</span>
	{#if error.message && !compact}
		<span class="reason">{error.message}</span>
	{/if}
</div>

<style>
	.tile-error {
		display: flex;
		flex-direction: column;
		gap: 0.15rem;
		color: var(--color-error);
		font-size: 0.85em;
		min-width: 0;
		overflow-wrap: anywhere;
	}

	.headline {
		font-weight: 600;
	}

	.reason {
		color: var(--color-text-muted);
		font-size: 0.9em;
		display: -webkit-box;
		-webkit-line-clamp: 3;
		line-clamp: 3;
		-webkit-box-orient: vertical;
		overflow: hidden;
	}
</style>
