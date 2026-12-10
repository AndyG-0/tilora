import { fireEvent, render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';

import EpicEarthScreensaver from './EpicEarthScreensaver.svelte';

function frame(n: number) {
	return {
		identifier: `id${n}`,
		time: `2026-12-03T0${n}:00:00Z`,
		caption: 'EPIC',
		lat: -12.4,
		lon: 177 - n * 15,
		image_url: `https://epic.gsfc.nasa.gov/archive/natural/2026/12/03/jpg/epic_${n}.jpg`,
	};
}

const data = {
	title: 'EPIC Earth',
	collection: 'natural' as const,
	cycle_seconds: 8,
	date: '2026-12-03',
	images: [frame(0), frame(1), frame(2)],
};

describe('EpicEarthScreensaver', () => {
	it('has back, play/pause and forward controls that keep the screensaver up', () => {
		const { container } = render(EpicEarthScreensaver, { props: { data } });
		const controls = container.querySelectorAll('button[data-screensaver-control]');
		expect(controls).toHaveLength(3);
	});

	it('steps frames, wrapping, and pauses the loop', async () => {
		render(EpicEarthScreensaver, { props: { data } });
		expect(screen.getByText(/1 \/ 3/)).toBeInTheDocument();

		await fireEvent.click(screen.getByRole('button', { name: 'Previous image' }));
		expect(screen.getByText(/3 \/ 3/)).toBeInTheDocument();
		expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();

		await fireEvent.click(screen.getByRole('button', { name: 'Next image' }));
		expect(screen.getByText(/1 \/ 3/)).toBeInTheDocument();
	});

	it('hides the controls when there is only one frame', () => {
		const { container } = render(EpicEarthScreensaver, { props: { data: { ...data, images: [frame(0)] } } });
		expect(container.querySelectorAll('button')).toHaveLength(0);
	});
});
