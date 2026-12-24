# groove-mcp

MCP (Model Context Protocol) server for music metadata search — **Deezer**, **Last.fm**, **ListenBrainz**, **MusicBrainz**, **Cover Art Archive**, **iTunes**, **Genius**, **LRCLIB** & **TheAudioDB**.

Exposes read-only music metadata tools to any MCP-compatible AI assistant (Claude Desktop, Vibe, etc.).

Includes a **SQLite cache** to reduce latency, respect rate limits, and enable offline access to previously fetched data.

## Features

### Cache (SQLite)
- `cache_stats` — View cache statistics (entries, size, by service)
- `cache_clear` — Clear cache entries (all or by service)
- `cache_clear_expired` — Remove expired entries only

Most API responses are automatically cached with **adaptive TTLs** based on
content age. Deezer uses a fixed **1-hour TTL** instead, because ranks, fan
counts, rights and availability are mutable even for old releases:

| Content Age | TTL | Example |
|------------|-----|---------|
| > 10 years | 30 days | Discovery (2001), RAM (2013) |
| 5-10 years | 7 days | Albums 2016-2021 |
| 1-5 years | 24 hours | Albums 2021-2025 |
| < 1 year | 1 hour | Recent releases |
| < 1 month | 15 minutes | Brand new releases (data in flux) |

When no release date is available, services fall back to default TTLs:
| Service | Default TTL |
|---------|-------------|
| MusicBrainz | 7 days |
| Cover Art Archive | 7 days |
| LRCLIB | 30 days |
| iTunes / Genius / TheAudioDB | 24 hours |
| Deezer / Last.fm / ListenBrainz | 1 hour |

### Deezer (no auth required for public data)

The historical tools keep their **normalized response contracts** for
compatibility. New atomic tools and high-level aggregators return **raw Deezer
JSON**, preserving all fields and pagination metadata (`data`, `total`, `next`,
`checksum`, etc.). API errors returned with HTTP 200 are raised explicitly.

### Historical normalized tools
- `deezer_search` — Search tracks, albums, artists, playlists, podcasts and
  radios, with `limit`/`index` pagination
- `deezer_track_info` — Normalized track metadata
- `deezer_album_info` — Normalized album metadata, including `track_count`
- `deezer_artist_info` — Normalized artist metadata
- `deezer_artist_top` — Artist's top tracks as a JSON array

### Raw atomic tools
- `deezer_artist_albums` — Artist's albums with pagination metadata
- `deezer_artist_related` — Related/similar artists with pagination metadata
- `deezer_artist_playlists` — Playlists associated with an artist
- `deezer_artist_radio` — Tracks from an artist's radio
- `deezer_album_tracks` — Album tracklist with pagination metadata
- `deezer_playlist_info` / `deezer_playlist_tracks` — Playlist metadata and tracks
- `deezer_radio_info` / `deezer_radio_tracks` — Radio metadata and tracks
- `deezer_chart` — All chart categories: tracks, albums, artists, playlists and
  podcasts, globally or for a genre

### High-level aggregators
- `deezer_artist_overview` — Combines artist info with selected `top`, `albums`,
  `related`, `playlists` and `radio` resources. Defaults to `top`, `albums` and
  `related`; calls the atomic functions concurrently.
- `deezer_album_overview` — Combines album metadata, tracks and full artist info.
- `deezer_track_overview` — Combines track metadata with full album and artist
  info. Missing relations are returned as `null`.

### Raw public endpoint access
`deezer_get` provides validated raw GET access to the other public catalog
endpoints, including:
- `/artist/{id}/fans`, `/album/{id}/fans`, `/playlist/{id}/fans`
- `/genre`, `/genre/{id}`, `/genre/{id}/artists`, `/genre/{id}/radios`,
  `/genre/{id}/podcasts`
- `/radio/lists`, `/radio/genres`
- `/chart/{genre_id}/tracks`, `/chart/{genre_id}/albums`,
  `/chart/{genre_id}/artists`, `/chart/{genre_id}/playlists`,
  `/chart/{genre_id}/podcasts`
- `/editorial`, `/editorial/{id}/selection`, `/editorial/{id}/charts`,
  `/editorial/{id}/releases`
- `/podcast/{id}`, `/podcast/{id}/episodes`, `/episode/{id}`

Only public read-only **catalog** endpoints are allowed. All user library and
profile endpoints, user search, OAuth endpoints, credentials and redirects are
rejected. Query parameters are limited to `q`, `limit`, `index`, `strict` and
`ordering`; pagination is clamped. Absolute `next` URLs are not accepted as
paths—use `index` for pagination.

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

### Genius (free, optional auth for higher rate limits)
- `genius_search_songs` — Search songs, returns lyrics URLs and annotation counts
- `genius_song_info` — Title, artist, album, release date, lyrics state
- `genius_song_annotations` — Annotations and explanations for a song
- `genius_artist_info` — Bio, social links, followers
- `genius_artist_songs` — Songs by an artist (sortable by popularity/title/date)

### LRCLIB (free, no auth required)
- `lrclib_search_lyrics` — Search synchronized (LRC) and plain-text lyrics
- `lrclib_get_lyrics` — Get lyrics for a specific track (with optional duration matching)

### TheAudioDB (free API key required)
- `theaudiodb_search_artists` — Bio, genre, country, artwork URLs
- `theaudiodb_artist_info` — Detailed artist info with biography
- `theaudiodb_artist_albums` — All albums by an artist
- `theaudiodb_search_albums` — Search albums with artwork
- `theaudiodb_album_tracks` — Tracklist with durations and music video URLs
- `theaudiodb_search_tracks` — Search tracks with video links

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

# Genius — optional, raises rate limits
# Get a token at https://genius.com/api-clients
GENIUS_ACCESS_TOKEN=your_token_here

# TheAudioDB — free key required
# Get a key at https://www.theaudiodb.com/
THEAUDIODB_API_KEY=your_key_here

# Cache — optional, defaults shown
CACHE_DB_PATH=~/.cache/groove-mcp/cache.db
CACHE_ENABLED=true
```

Deezer, MusicBrainz, Cover Art Archive, iTunes, LRCLIB and most ListenBrainz endpoints work without any configuration. TheAudioDB works with the public test key `123` if no key is provided.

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
