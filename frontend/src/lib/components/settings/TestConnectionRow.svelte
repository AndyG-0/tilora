<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { get } from 'svelte/store';
	import type { NetworkTestConnectionResult } from '#lib/api.js';

	// One "Test connection" button plus its inline ✓/✗ result. `run` gets the
	// form's current (unsaved) values to the backend; the backend always
	// answers `{ok, detail, error}`, so a thrown error here means our own
	// backend couldn't be reached.
	let {
		run,
		label,
		disabled = false,
	}: { run: () => Promise<NetworkTestConnectionResult>; label?: string; disabled?: boolean } = $props();

	let testing = $state(false);
	let result = $state<NetworkTestConnectionResult | null>(null);

	async function test() {
		testing = true;
		result = null;
		try {
			result = await run();
		} catch {
			result = { ok: false, detail: null, error: get(_)('common.backend_unreachable') };
		} finally {
			testing = false;
		}
	}
</script>

<div class="test-row">
	<button type="button" class="test" disabled={testing || disabled} onclick={test}>
		{testing ? $_('common.testing') : (label ?? $_('common.test_connection'))}
	</button>
	{#if result}
		<span class="test-result" class:ok={result.ok} class:fail={!result.ok} role="status">
			{result.ok
				? $_('network_settings.test_ok', { values: { detail: result.detail ?? '' } })
				: $_('network_settings.test_fail', { values: { error: result.error ?? '' } })}
		</span>
	{/if}
</div>

<style>
	.test-row {
		display: flex;
		align-items: center;
		gap: 0.75rem;
		flex-wrap: wrap;
		min-width: 0;
	}

	.test {
		align-self: flex-start;
		background: none;
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.5rem 1rem;
		color: var(--color-accent);
		cursor: pointer;
	}

	.test:disabled {
		opacity: 0.6;
		cursor: default;
	}

	.test-result {
		font-size: 0.85rem;
		min-width: 0;
		overflow-wrap: anywhere;
	}

	.test-result.ok {
		color: var(--color-success);
	}

	.test-result.fail {
		color: var(--color-error);
	}
</style>
