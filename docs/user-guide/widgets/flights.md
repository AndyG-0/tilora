# Flights (ADS-B / Radar) Widget

The **Flights** widget (`type: flights`) tracks aircraft flying overhead in real time using the free, community-run [adsb.lol](https://adsb.lol) ADS-B feed.

Flight data © [adsb.lol](https://www.adsb.lol/), licensed under the [Open Database License (ODbL 1.0)](https://opendatacommons.org/licenses/odbl/1-0/). The tile, detail view and screensaver show this credit. Tilora only displays the data; it does not republish it or build a database from it.

---

## Features

- **Live Overhead Radar**: Displays aircraft within a configurable radius of your coordinates.
- **Aircraft Telemetry**: Shows callsign, flight route (origin/destination), altitude, ground speed, and heading.
- **Visual Aircraft Icons & Photos**: Automatically determines aircraft category (Jet, Propeller, Helicopter) and renders high-quality aircraft photos and commercial airline logos.
- **Interactive Map View**: Tap the tile to view an interactive Leaflet radar map tracking live flight paths.
- **Screensaver List/Map Rotation**: When shown in the ambient screensaver, this widget automatically rotates between the departure-board-style flight list and an ambient (non-interactive, auto-fit) map view, with a dot indicator tracking which is showing.

---

## Configuration (`dashboard.yaml`)

```yaml
- id: flights
  type: flights
  enabled: true
  layout: { col: 2, row: 1, colSpan: 2, rowSpan: 1 }
  settings:
    latitude: 32.7555
    longitude: -97.3308
    location_name: "Fort Worth, TX"
    radius_nm: 15 # Search radius in nautical miles
```

---

## Troubleshooting

When the feed fails, the tile says why instead of showing "No aircraft nearby":

- **Rate limited by the service**: adsb.lol allows **500 requests a day per IP address** without a key ([API docs](https://www.adsb.lol/docs/open-data/api/)); a free key from [adsb.lol/request](https://www.adsb.lol/request) raises that to 1,000, and feeding adsb.lol with your own receiver raises it further. Tilora stays under the limit on its own: all users, locations, tiles, detail views and route lookups share one request budget of 90% of whatever limit adsb.lol reports, spread evenly over the day. Without a key that works out to roughly one position update every 3–4 minutes for one location; between updates the tile keeps showing the latest list. Route lookups only use adsb.lol when there is budget to spare. If adsb.lol still answers HTTP 429, Tilora waits out the full `Retry-After` (up to a day) and shows the last good list marked **Cached** meanwhile. To add a key, go to **Admin → Settings → adsb.lol (Nearby Flights)**.
- **Can't reach the service**: the backend has no route to `api.adsb.lol` (DNS, firewall, or an outage).

Admins can see the full technical error, and when the widget last succeeded, in the **Health** line on the **Reports** page.
