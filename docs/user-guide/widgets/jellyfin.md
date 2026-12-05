# Jellyfin Media Server Widget

The **Jellyfin** widget (`type: jellyfin`) integrates with self-hosted Jellyfin media servers to showcase recently added media, in-progress viewing sessions, and control playback.

---

## Features

- **Recently Added Media**: Displays posters, episode titles, and metadata for new movies, shows, and music.
- **Active Playback Sessions**: Shows live playback progress, client names, and transcoding status across your home network.
- **In-App Streaming**: Play audio and video directly inside the dashboard using Direct Play or HLS transcoding.
- **Authentication**: Supports server-wide admin API keys or user account login with permission awareness.

---

## Configuration

Configure host and credentials under **Settings → Admin settings → Jellyfin** or in `dashboard.yaml`:

```yaml
- id: jellyfin
  type: jellyfin
  enabled: true
  layout: { col: 3, row: 9, colSpan: 2, rowSpan: 1 }
  settings:
    host: "jellyfin.local"
    port: 8096
    use_https: false
    auth_mode: api_key # "api_key" or "password"
    library_ids: [] # Optional: limit to specific library folders
```

---

## Troubleshooting

Use **Settings → Admin settings → Jellyfin → Test connection** to check the host and credentials; it reports the server's name and version, or why it failed.

If something goes wrong after setup, the tile shows the reason in place of "Nothing to show yet":

- **Sign-in or API key rejected**: the API key was revoked, or the username/password changed. Create a new key under **Jellyfin Dashboard → API Keys**.
- **Can't reach the service**: check the host, port and HTTPS setting.

Tilora authenticates with the standard `Authorization: MediaBrowser … Token="…"` header, so it keeps working on Jellyfin 10.11+ servers that have the legacy `X-Emby-Token` header turned off (the default from Jellyfin 12). Admins can see the full error on the **Reports** page.
