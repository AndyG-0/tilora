import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';

import NASAApodScreensaver from './NASAApodScreensaver.svelte';

const baseData = {
	title: 'NASA APOD',
	available: true,
	apod_title: 'The Horsehead Nebula',
	date: '2026-12-07',
	media_type: 'image',
	url: 'https://example.test/horsehead.jpg',
	hdurl: 'https://example.test/horsehead_hd.jpg',
	copyright: 'Jane Astronomer',
	cached_image: null,
};

describe('NASAApodScreensaver', () => {
	it('shows the full-resolution picture with a caption', () => {
		const { container, getByText } = render(NASAApodScreensaver, { props: { data: baseData } });

		expect(container.querySelector('img.image')?.getAttribute('src')).toBe(baseData.hdurl);
		expect(getByText('The Horsehead Nebula')).toBeTruthy();
		expect(getByText('© Jane Astronomer')).toBeTruthy();
	});

	it('falls back to the next URL when an image fails to load', async () => {
		const { container } = render(NASAApodScreensaver, { props: { data: baseData } });

		await fireEvent.error(container.querySelector('img.image')!);

		expect(container.querySelector('img.image')?.getAttribute('src')).toBe(baseData.url);
	});

	it('does not use the video page URL as an image', () => {
		const { container } = render(NASAApodScreensaver, {
			props: { data: { ...baseData, media_type: 'video', url: 'https://example.test/player', hdurl: null } },
		});

		expect(container.querySelector('img.image')).toBeNull();
		expect(container.querySelector('.empty')).toBeTruthy();
	});

	it('shows the unavailable message when there is no picture', () => {
		const { container } = render(NASAApodScreensaver, { props: { data: { title: 'NASA APOD', available: false } } });

		expect(container.querySelector('img.image')).toBeNull();
		expect(container.querySelector('.empty')).toBeTruthy();
	});
});
