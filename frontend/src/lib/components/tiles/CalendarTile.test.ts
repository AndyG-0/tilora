import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';

const { goto, widgetSummary } = vi.hoisted(() => ({ goto: vi.fn(), widgetSummary: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/api.js', () => ({ api: { widgetSummary } }));

import CalendarTile from './CalendarTile.svelte';

describe('CalendarTile', () => {
	it('shows a not-connected state', async () => {
		widgetSummary.mockResolvedValue({ connected: false, events: [] });

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Not connected')).toBeInTheDocument();
	});

	it('shows an auth-error state when caldav credentials are rejected', async () => {
		widgetSummary.mockResolvedValue({ connected: true, events: [], auth_error: true });

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Calendar sign-in failed — check Settings')).toBeInTheDocument();
	});

	it('shows a no-events state when connected', async () => {
		widgetSummary.mockResolvedValue({ connected: true, events: [] });

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('No upcoming events')).toBeInTheDocument();
	});

	it('renders upcoming events', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			events: [{ id: 'e1', title: 'Team sync', start: '2026-01-01T10:00:00Z', all_day: false, location: null }],
		});

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Team sync')).toBeInTheDocument();
	});

	it('shows a formatted date/time and color dot per event', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			events: [
				{
					id: 'e1',
					title: 'Team sync',
					start: '2026-01-01T10:00:00Z',
					all_day: false,
					location: null,
					color: '#2a78d6',
				},
				{
					id: 'e2',
					title: 'Holiday',
					start: '2026-01-02',
					all_day: true,
					location: null,
					color: null,
				},
			],
		});

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		await screen.findByText('Team sync');

		const timedFormatted = new Intl.DateTimeFormat(undefined, {
			weekday: 'short',
			hour: 'numeric',
			minute: '2-digit',
		}).format(new Date('2026-01-01T10:00:00Z'));
		const allDayFormatted = new Intl.DateTimeFormat(undefined, {
			weekday: 'short',
			month: 'short',
			day: 'numeric',
		}).format(new Date('2026-01-02'));

		expect(screen.getByText(timedFormatted)).toBeInTheDocument();
		expect(screen.getByText(allDayFormatted)).toBeInTheDocument();
	});

	it('renders recurring events sharing the same event id', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			events: [
				{
					id: '4FDBD098-5027-444B-A945-1CEFF12F66E9',
					title: 'Daily Standup',
					start: '2026-01-01T09:00:00Z',
					all_day: false,
					location: null,
				},
				{
					id: '4FDBD098-5027-444B-A945-1CEFF12F66E9',
					title: 'Daily Standup',
					start: '2026-01-02T09:00:00Z',
					all_day: false,
					location: null,
				},
			],
		});

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		const standupItems = await screen.findAllByText('Daily Standup');
		expect(standupItems).toHaveLength(2);
	});

	it('shows the location and keeps events past the fifth for tall tiles', async () => {
		widgetSummary.mockResolvedValue({
			connected: true,
			events: Array.from({ length: 7 }, (_, i) => ({
				id: `e${i}`,
				title: `Event ${i}`,
				start: `2026-01-0${i + 1}T10:00:00Z`,
				all_day: false,
				location: i === 0 ? 'Room 4' : null,
			})),
		});

		render(CalendarTile, { props: { widgetId: 'calendar', refreshIntervalSeconds: 60 } });

		expect(await screen.findByText('Room 4')).toBeInTheDocument();
		expect(screen.getByText('Event 4').closest('li')).not.toHaveClass('tile-more-h');
		expect(screen.getByText('Event 5').closest('li')).toHaveClass('tile-more-h');
	});
});
