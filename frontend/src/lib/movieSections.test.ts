import { describe, expect, it } from 'vitest';
import { orderSections } from './movieSections';

const SECTIONS = [{ key: 'popular_movies' }, { key: 'trending_movies' }, { key: 'popular_tv_shows' }];

describe('orderSections', () => {
	it('keeps the default order when no order is given', () => {
		expect(orderSections(SECTIONS, undefined).map((s) => s.key)).toEqual([
			'popular_movies',
			'trending_movies',
			'popular_tv_shows',
		]);
	});

	it('follows the given order and keeps unlisted sections after it', () => {
		expect(orderSections(SECTIONS, ['trending_movies']).map((s) => s.key)).toEqual([
			'trending_movies',
			'popular_movies',
			'popular_tv_shows',
		]);
	});
});
