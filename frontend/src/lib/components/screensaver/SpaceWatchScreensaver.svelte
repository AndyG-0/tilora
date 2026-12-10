<script lang="ts">
	import type { SpaceWatchDetail, SpaceWeatherSummary } from '#lib/api.js';
	import AsteroidRadar, { CLOSE_LD } from '#lib/components/space/AsteroidRadar.svelte';
	import { _, locale } from 'svelte-i18n';

	let { data }: { data: SpaceWatchDetail } = $props();

	const LIST_COUNT = 6;

	const asteroids = $derived(data?.asteroids ?? []);
	const weather = $derived(data?.space_weather ?? null);

	// Tapping a radar dot or a row picks that asteroid in both places. A pick
	// that isn't in the top LIST_COUNT rows is added below them so it still shows.
	let selectedId = $state<string | null>(null);
	const listed = $derived.by(() => {
		const top = asteroids.slice(0, LIST_COUNT);
		const picked = asteroids.find((a) => a.id === selectedId);
		return picked && !top.includes(picked) ? [...top, picked] : top;
	});

	function toggle(id: string) {
		selectedId = selectedId === id ? null : id;
	}

	function when(iso: string | null): string {
		if (!iso) return '';
		return new Date(iso).toLocaleString($locale ?? undefined, { weekday: 'short', hour: 'numeric' });
	}

	function kpLabel(w: SpaceWeatherSummary): string {
		if (w.g_scale) return $_('space_watch.tile.storm', { values: { scale: w.g_scale } });
		if (w.quiet) return $_('space_watch.tile.quiet');
		return w.max_kp != null ? `Kp ${w.max_kp.toFixed(0)}` : $_('space_watch.tile.active');
	}

	function kpTone(w: SpaceWeatherSummary): string {
		if (w.g_scale && w.g_scale >= 'G3') return 'severe';
		if (w.g_scale) return 'storm';
		return w.quiet ? 'quiet' : 'active';
	}
</script>

<div class="stage">
	<div class="main">
		{#if asteroids.length}
			<div class="radar">
				<AsteroidRadar {asteroids} bind:selectedId />
			</div>
		{/if}
		<div class="list">
			<h2 class="title">{data?.title || $_('space_watch.tile.title')}</h2>
			{#if asteroids.length}
				<div class="heading">
					{$_('space_watch.tile.asteroids_heading', {
						values: { count: data.asteroid_count ?? asteroids.length },
					})}
				</div>
				{#each listed as asteroid (asteroid.id)}
					<div
						class="rock"
						class:selected={asteroid.id === selectedId}
						role="button"
						tabindex="0"
						aria-pressed={asteroid.id === selectedId}
						data-screensaver-control
						onclick={() => toggle(asteroid.id)}
						onkeydown={(e) => {
							if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault();
								toggle(asteroid.id);
							}
						}}
					>
						<span
							class="marker"
							class:hazardous={asteroid.hazardous}
							class:close={!asteroid.hazardous && asteroid.miss_lunar < CLOSE_LD}
						></span>
						<span class="name">{asteroid.name}</span>
						<span class="distance">{asteroid.miss_lunar.toFixed(1)} LD</span>
						<span class="when">{when(asteroid.close_approach_at)}</span>
					</div>
				{/each}
				{#if (data.hazardous_count ?? 0) > 0}
					<div class="note hazard">
						{$_('space_watch.tile.hazardous_count', { values: { count: data.hazardous_count } })}
					</div>
				{/if}
			{:else if data?.asteroids_error}
				<div class="note">{$_('space_watch.tile.asteroids_unavailable')}</div>
			{:else}
				<div class="note">{$_('space_watch.tile.no_asteroids')}</div>
			{/if}
		</div>
	</div>

	{#if weather}
		<div class="weather">
			<span class="kp {kpTone(weather)}">{kpLabel(weather)}</span>
			<div class="stat">
				<span class="label">{$_('space_watch.tile.strongest_flare')}</span>
				<span class="value">{weather.strongest_flare?.class_type ?? '—'}</span>
			</div>
			<div class="stat">
				<span class="label">{$_('space_watch.tile.cmes')}</span>
				<span class="value">{weather.cme_count}</span>
			</div>
			<div class="stat">
				<span class="label">{$_('space_watch.tile.max_kp')}</span>
				<span class="value">{weather.max_kp != null ? weather.max_kp.toFixed(1) : '—'}</span>
			</div>
		</div>
	{:else if data?.space_weather_error}
		<div class="weather"><span class="note">{$_('space_watch.tile.weather_unavailable')}</span></div>
	{/if}
</div>

<style>
	.stage {
		height: 100%;
		width: 100%;
		display: flex;
		flex-direction: column;
		background: #000;
		color: #e6e9ef;
		padding: 2.5rem;
		box-sizing: border-box;
		gap: 1.5rem;
	}

	.main {
		flex: 1;
		min-height: 0;
		display: flex;
		align-items: center;
		gap: 3rem;
	}

	.radar {
		flex: 0 0 50%;
		height: 100%;
		min-width: 0;
		display: flex;
		align-items: center;
		justify-content: center;
	}

	.list {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
		gap: 0.9rem;
	}

	.title {
		margin: 0;
		font-size: 2.25rem;
		font-weight: 600;
	}

	.heading {
		font-size: 1.1rem;
		color: #b8bec8;
	}

	.rock {
		display: flex;
		align-items: center;
		gap: 0.8rem;
		font-size: 1.5rem;
		/* Negative margin keeps text aligned with the heading while the
		   highlight gets some room around it. */
		margin: 0 -0.75rem;
		padding: 0.25rem 0.75rem;
		border-radius: 0.6rem;
		cursor: pointer;
		transition: background 0.15s ease;
	}

	.rock.selected {
		background: rgba(91, 141, 250, 0.22);
		box-shadow: inset 4px 0 0 #5b8dfa;
	}

	.rock:focus-visible {
		outline: 2px solid #5b8dfa;
		outline-offset: 2px;
	}

	.marker {
		flex-shrink: 0;
		width: 0.8rem;
		height: 0.8rem;
		border-radius: 50%;
		background: #8a919c;
	}

	.marker.close {
		background: var(--color-warning);
	}

	.marker.hazardous {
		background: var(--color-error);
	}

	.name {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.distance {
		flex-shrink: 0;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}

	.when {
		flex-shrink: 0;
		font-size: 1.05rem;
		color: #b8bec8;
		min-width: 6rem;
		text-align: right;
	}

	.note {
		font-size: 1.2rem;
		color: #b8bec8;
	}

	.note.hazard {
		color: var(--color-error);
	}

	.weather {
		flex-shrink: 0;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 3rem;
		border-top: 1px solid #2a2f38;
		padding-top: 1.25rem;
	}

	.kp {
		font-size: 1.1rem;
		font-weight: 600;
		padding: 0.25rem 0.9rem;
		border-radius: 999px;
		border: 1px solid #555;
		color: #b8bec8;
	}

	.kp.quiet {
		color: var(--color-success);
		border-color: var(--color-success);
	}

	.kp.storm {
		color: var(--color-warning);
		border-color: var(--color-warning);
	}

	.kp.severe {
		color: var(--color-error);
		border-color: var(--color-error);
	}

	.stat {
		display: flex;
		flex-direction: column;
		align-items: center;
	}

	.label {
		font-size: 0.95rem;
		color: #b8bec8;
	}

	.value {
		font-size: 1.6rem;
		font-weight: 600;
	}
</style>
