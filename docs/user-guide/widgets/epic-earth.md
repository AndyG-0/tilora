# EPIC Earth

The **EPIC Earth** widget (`type: epic_earth`) shows the whole sunlit Earth, photographed by NASA's EPIC camera on the DSCOVR spacecraft about 1.5 million km away.

---

## Features

- **A turning planet**: EPIC takes a dozen or so pictures a day as Earth rotates. The tile cross-fades through the latest day's pictures so Earth appears to turn, loading each picture before showing it.
- **Caption**: when each picture was taken (UTC) and, on wider tiles, the latitude and longitude at its centre.
- **Detail view**: the full picture, play/pause, a slider to step through the day's frames, and a link to the full-size image.
- **Screensaver**: can be added to the ambient screensaver as a full-screen slide.
- **No key needed**: pictures come from NASA's public EPIC archive at epic.gsfc.nasa.gov, so this widget never uses your NASA key's hourly allowance.

---

## Configuration (`dashboard.yaml`)

```yaml
- id: epic_earth
  type: epic_earth
  enabled: true
  layout: { col: 3, row: 4, colSpan: 1, rowSpan: 1 }
  settings:
    title: "EPIC Earth"
    collection: natural # natural (true colour) or enhanced
    cycle_seconds: 8 # how long each picture shows (2–120)
```

## Troubleshooting

- **Pictures are a day or two old**: that's normal. NASA processes and publishes EPIC pictures in batches, usually one to two days behind. Tilora checks for a new day every 3 hours.
- **"No EPIC images available yet"**: NASA's feed answered with no pictures. It usually fills in on the next check.
