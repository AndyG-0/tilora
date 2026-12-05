# Space Watch

The **Space Watch** widget (`type: space_watch`) shows asteroids passing Earth this week and the week's space weather, from NASA's Open APIs.

---

## Features

- **Close asteroids**: every asteroid NASA's NeoWs feed lists for the next seven days, nearest first, with miss distance in lunar distances (1 LD ≈ 384,400 km, the Moon's distance), speed, estimated size and closest-approach time.
- **Asteroid radar**: a dial with Earth at the centre and the Moon's orbit drawn for scale. Distance from the centre is to scale on a log axis (0.1 to 100 LD). NASA doesn't give a direction, so dots are spaced around the dial in date order: the angle shows _when_, not _where_. Red dots are asteroids NASA lists as potentially hazardous, amber ones pass within 5 LD. Tap or hover a dot for its details.
- **Space weather**: solar flares, coronal mass ejections (CMEs) and geomagnetic storms from NASA's DONKI service over the last seven days. The header chip shows the strongest storm on NOAA's G-scale (G1–G5), or **Quiet**.
- **Grows with its size**: at 1×1 it shows the nearest asteroid; wider tiles add the radar and the next two; taller tiles add a flare / CME / Kp strip.
- **Detail view**: a large radar, the full asteroid table with links to JPL, the week's flares, CMEs and storms, and NASA's space weather notices.

---

## API key

Space Watch needs a free NASA key from [api.nasa.gov](https://api.nasa.gov/). Enter it in **Settings → NASA** (and press **Test**), or set `NASA_API_KEY` in `backend/.env`. Without a key the tile says so.

A key allows 1,000 requests an hour. Tilora caches asteroids for 6 hours and space weather for an hour, shared by every Space Watch tile, so a tile uses a handful of requests a day. If NASA does rate limit the key, every NASA call pauses until the limit resets instead of retrying.

## Configuration (`dashboard.yaml`)

```yaml
- id: space_watch
  type: space_watch
  enabled: true
  layout: { col: 1, row: 4, colSpan: 2, rowSpan: 1 }
  settings:
    title: "Space Watch"
```

## Troubleshooting

- **"Asteroid data unavailable" or "Space weather unavailable"**: one of NASA's two services didn't answer; the other half of the tile keeps working. If both fail the tile shows the error.
- **"rejected the API key"**: the key is wrong or was revoked. Check it in Settings with **Test**.
- **"Potentially hazardous"** is NASA's label for larger asteroids whose orbits come close to Earth's. It does not mean an impact is expected.
