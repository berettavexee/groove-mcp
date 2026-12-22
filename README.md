# groove-mcp

MCP (Model Context Protocol) server for music metadata search — **Deezer** & **Last.fm**.

Exposes read-only music metadata tools to any MCP-compatible AI assistant (Claude Desktop, Vibe, etc.).

## Features

### Deezer (no auth required)
- `deezer_search` — Search tracks, albums, artists, playlists
- `deezer_track_info` — BPM, ISRC, duration, artist, album
- `deezer_album_info` — Tracklist, label, release date, cover URLs, genres
- `deezer_artist_info` — Name, picture, fan count, album count
- `deezer_artist_top` — Artist's top tracks

### Last.fm (API key required)
- `lastfm_search_tracks` / `lastfm_search_artists` — Search
- `lastfm_track_info` — Tags, listeners, playcount, wiki, similar tracks
- `lastfm_artist_info` — Bio, tags, similar artists, stats
- `lastfm_album_info` — Tags, wiki, tracklist, stats
- `lastfm_similar_tracks` / `lastfm_similar_artists` — Discover similar music

## Installation

```bash
cd ~/code/groove-mcp
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Configuration

Create a `.env` file for Last.fm (get a key at https://www.last.fm/api/account/create):

```bash
LASTFM_API_KEY=your_api_key_here
LASTFM_API_SECRET=your_api_secret_here
```

Deezer tools work without any configuration.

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
