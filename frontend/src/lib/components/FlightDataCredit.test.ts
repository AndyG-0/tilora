import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';

import FlightDataCredit from './FlightDataCredit.svelte';

describe('FlightDataCredit', () => {
	it('credits adsb.lol and names the ODbL licence', () => {
		const { container } = render(FlightDataCredit);

		expect(container.textContent).toBe('Data: adsb.lol (ODbL 1.0)');
		expect(container.querySelector('a')).toBeNull();
	});

	it('links the source and the licence when asked', () => {
		render(FlightDataCredit, { props: { linked: true } });

		expect(screen.getByRole('link', { name: 'adsb.lol' })).toHaveAttribute('href', 'https://www.adsb.lol/');
		expect(screen.getByRole('link', { name: 'ODbL 1.0' })).toHaveAttribute(
			'href',
			'https://opendatacommons.org/licenses/odbl/1-0/',
		);
	});
});
