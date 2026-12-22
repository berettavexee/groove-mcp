# groove-mcp

MCP (Model Context Protocol) server for music metadata search — **Deezer**, **Last.fm**, **ListenBrainz**, **MusicBrainz**, **Cover Art Archive** & **iTunes**.

Exposes read-only music metadata tools to any MCP-compatible AI assistant (Claude Desktop, Vibe, etc.).

## Features

### Deezer (no auth required)
- `deezer_search` — Search tracks, albums, artists, playlists
- `deezer_track_info` — BPM, ISRC, duration, artist, album
- `deezer_album_info` — Tracklist, label, release date, cover URLs, genres
- `deezer_artist_info` — Name, picture, fan count, album count
- `deezer_artist_top` — Artist's top tracks

### Last.fm (⚠️ Pro subscription required since Dec 2026)
- `lastfm_search_tracks` / `lastfm_search_artists` — Search
- `lastfm_track_info` — Tags, listeners, playcount, wiki, similar tracks
- `lastfm_artist_info` — Bio, tags, similar artists, stats
- `lastfm_album_info` — Tags, wiki, tracklist, stats
- `lastfm_similar_tracks` / `lastfm_similar_artists` — Discover similar music

### ListenBrainz (free, open source — MetaBrainz Foundation)
- `listenbrainz_user_stats` — Total listens, top artists, top tracks for a user
- `listenbrainz_user_top_artists` / `listenbrainz_user_top_tracks` — User's top by time range
- `listenbrainz_user_playing_now` — What a user is listening to right now
- `listenbrainz_user_recent_listens` — Recent listening history
- `listenbrainz_sitewide_top_artists` / `listenbrainz_sitewide_top_tracks` — Global trends
- `listenbrainz_metadata_lookup` — MusicBrainz MBIDs and tags for a recording
- `listenbrainz_search_recordings` — Fuzzy recording search (Labs)

### MusicBrainz (no auth required, 1 req/s rate limit)
- `musicbrainz_search_recordings` / `musicbrainz_search_releases` / `musicbrainz_search_artists` — Search
- `musicbrainz_recording_info` — MBID, ISRCs, artist credits, releases
- `musicbrainz_release_info` — Label, barcode, country, tracklist
- `musicbrainz_artist_info` — Bio, aliases, tags, life span
- `musicbrainz_lookup_isrc` — Cross-reference tracks by ISRC code

### Cover Art Archive (no auth required)
- `coverart_get` — All cover images for a release (front, back, booklet...)
- `coverart_front_url` — Direct URL to front cover (250px or 500px)

### iTunes Search API (no auth required)
- `itunes_search_tracks` / `itunes_search_albums` / `itunes_search_artists` — Search
- `itunes_album_tracks` — All tracks from an album
- `itunes_artist_albums` — All albums from an artist

## Installation

```bash
cd ~/code/groove-mcp
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Configuration

Create a `.env` file for services that need credentials:

```bash
# Last.fm — requires a Pro subscription (€4.99/mois) since Dec 2026
# Get a key at https://www.last.fm/api/account/create
LASTFM_API_KEY=your_api_key_here
LASTFM_API_SECRET=your_api_secret_here

# ListenBrainz — optional, for authenticated endpoints
# Get a token at https://listenbrainz.org/settings/
LISTENBRAINZ_TOKEN=your_token_here
```

Deezer, MusicBrainz, Cover Art Archive, iTunes and most ListenBrainz endpoints work without any configuration.

## Usage with Claude Desktop

Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "groove": {
      "command": "/home/beretta/code/groove-mcp/.venv/bin/groove-mcp",
      "env": {
        "LASTFM_API_KEY": "your_api_key_here"
      }
    }
  }
}
```

## Usage with Vibe

```bash
vibe mcp add groove -- /home/beretta/code/groove-mcp/.venv/bin/groove-mcp
```

## Development

```bash
# Run tests
.venv/bin/python -m pytest

# Lint
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

## License

MIT
