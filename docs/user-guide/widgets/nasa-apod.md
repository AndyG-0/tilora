# NASA Astronomy Picture of the Day (APOD)

The **NASA APOD** widget (`type: nasa_apod`) brings NASA's daily Astronomy Picture of the Day to your smart display.

---

## Features

- **Daily Space Imagery**: Automatically updates daily with stunning cosmic photography, planetary observations, and deep-space telescope captures.
- **Detailed Explanations**: Tap the tile to read full scientific descriptions written by professional astronomers.
- **Ambient Screensaver Support**: Renders in full resolution as part of the ambient screensaver cycle.
- **Zero Config**: No API key needed. Pictures come from NASA's public APOD feed on [science.nasa.gov](https://science.nasa.gov/astronomy-picture-of-the-day/).

---

## Configuration (`dashboard.yaml`)

```yaml
- id: nasa_apod
  type: nasa_apod
  enabled: true
  layout: { col: 1, row: 3, colSpan: 1, rowSpan: 1 }
  settings:
    title: "Astronomy Picture of the Day"
```

> [!NOTE]
> APOD moved to science.nasa.gov in 2026. The old `api.nasa.gov/planetary/apod` API (and its `DEMO_KEY`/`NASA_API_KEY`) started timing out and answering HTTP 503, and NASA archived it on 2026-12-01. Tilora now reads the keyless feed instead, so there is no NASA key to set. An old `NASA_API_KEY` line in `backend/.env` is ignored and can be removed.

## Troubleshooting

- **"NASA's picture service is unavailable"**: NASA's feed didn't answer. Tilora waits 15 minutes before asking again (or as long as NASA's `Retry-After` says when it rate limits), and meanwhile keeps showing the last picture it fetched, marked **Cached**.
- **Video days**: the feed has no embeddable player, so the tile and detail view show a still, and the detail view links to NASA's page, where the video plays.
- **Picture missing but the title shows**: Tilora keeps its own copy of each picture (the last 14) and shows that copy. Pictures fetched before the move may point at old `apod.nasa.gov` links, which now lead to a web page instead of an image. The picture comes back with the next successful fetch.
