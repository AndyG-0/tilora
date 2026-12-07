import { fireEvent, render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import BookmarkIcon from './BookmarkIcon.svelte';

describe('BookmarkIcon', () => {
	it('uses the manual icon first, then the backend favicon, then a generic icon', async () => {
		const { container } = render(BookmarkIcon, {
			props: { bookmark: { name: 'NAS', url: 'http://nas.local:5000/', icon: 'https://cdn.test/nas.png' } },
		});

		let img = container.querySelector('img')!;
		expect(img.getAttribute('src')).toBe('https://cdn.test/nas.png');

		await fireEvent.error(img);
		img = container.querySelector('img')!;
		expect(img.getAttribute('src')).toBe(
			'http://api.test/api/bookmarks/icon?url=' + encodeURIComponent('http://nas.local:5000/'),
		);

		await fireEvent.error(img);
		expect(container.querySelector('img')).toBeNull();
		expect(screen.getByTestId('generic-bookmark-icon')).toBeInTheDocument();
	});

	it('shows the generic icon straight away when the url is not http(s)', () => {
		const { container } = render(BookmarkIcon, { props: { bookmark: { name: 'Bad', url: 'not a url' } } });

		expect(container.querySelector('img')).toBeNull();
		expect(screen.getByTestId('generic-bookmark-icon')).toBeInTheDocument();
	});
});
