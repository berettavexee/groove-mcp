<div align="center">

<img src="assets/mascot.png" alt="The groove-mcp mascot: a long-haired dude in a cardigan, sitting cross-legged with headphones around his neck" width="340">

# groove-mcp

**Your AI assistant knows music. Now it can check its facts, and make you a playlist.**

[![CI](https://github.com/berettavexee/groove-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/berettavexee/groove-mcp/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

</div>

groove-mcp is an [MCP](https://modelcontextprotocol.io) server for music metadata. It
merges **Deezer**, **MusicBrainz**, **ListenBrainz**, **Cover Art Archive**, **iTunes**,
**LRCLIB**, **TheAudioDB** and **Wikipedia**, plus **Genius** and **Last.fm** with a key.

- **One question, one answer.** A single call queries several catalogs, matches the
  results, and returns one record: album, original date, label, genres, credits, cover.
- **Playlists ready to import.** Songs, albums, artists or a style become a CSV file, which
  services such as TuneMyMusic or Soundiiz send to your streaming account.
- **No account needed.** Everything but Genius and Last.fm works without any key.
- **Easy on the services.** Requests are spaced and cached, and when a catalog is down, the
  others still answer.

## Why not just ask the assistant?

On its own, an assistant answers from memory. It may invent a song, or give the year of a
reissue, and sound just as sure as when it is right. With groove-mcp:

- **Invented songs stay out of your playlists.** Every track is looked up on Deezer. Ask for
  "Radiohead - Purple Elephant Sunrise", which does not exist: it comes back as not found,
  along with real songs of Radiohead.
- **Facts come from recognized catalogs.** Dates, credits and genres are those of
  MusicBrainz, Deezer and the others, and `sources` tells which ones answered.
- **The data can be reused.** Tracks come with their
  [ISRC](https://en.wikipedia.org/wiki/International_Standard_Recording_Code), the
  international code of a recording: other catalogs and streaming services can find the
  same recording, rather than one with a similar title.
- **Artists with the same name are not mixed up.** "Covenant" is a Swedish electronic band,
  the former name of a Norwegian black metal one, and at least four others. LISA sings in
  BLACKPINK, LiSA sings anime themes in Japan. Catalogs are matched through the page of the
  artist on Deezer rather than its name. You choose with a few words: "Covenant (black
  metal)" is the Norwegian band, in an artist sheet as in a playlist.
- **Foreign titles are less of a puzzle.** A song is often known by a transcription that
  catalogs do not use. groove-mcp suggests the original title:

  | You ask for | It suggests |
  |---|---|
  | Kino - Gruppa krovi | Группа крови by Кино |
  | Zemfira - Iskala | ИСКАЛА by Земфира |
  | YOASOBI - Yoru ni Kakeru | 夜に駆ける by YOASOBI |

The assistant still writes the final answer, and catalogs have mistakes of their own. But
there is now something to check it against.

## Quick start

With [uv](https://docs.astral.sh/uv/) and Claude Code:

```bash
claude mcp add groove --scope user --env GROOVE_SERVICES=music \
  -- uvx --from git+https://github.com/berettavexee/groove-mcp groove-mcp
```

Then ask for what you want:

> *Make me a 30-minute city pop playlist.*

The assistant calls `music_playlist_build`, which answers:

```json
{
  "name": "Playlist city pop",
  "duration": "31:09",
  "track_count": 6,
  "tracks": [
    "Anri - WINDY SUMMER (4:06)",
    "Miki Matsubara - Mayonaka no Door~stay with me (5:12)",
    "Kingo Hamada - Midnight Cruisin' (4:43)",
    "Tomoko Aran - Midnight Pretenders (5:45)",
    "Minako Yoshida - Light'n Up (5:47)",
    "Taeko Onuki - 4:00 A.M. (5:36)"
  ]
}
```

Other things to try:

- *A two-hour playlist of Eurodance hits released between 1992 and 1998.*
- *Here are my favorite albums of the year: make a playlist with two songs of each.*
- *Who produced "Bitter Sweet Symphony", and which orchestra plays on it?*
- *Which artists are similar to Indochine?*

See [Installation](#installation) for the other clients, and
[Configuration](#configuration) for the keys and the choice of the tools.

## Features

### Unified lookups — start here
One call queries several catalogs, matches the results through ISRC or barcode, and
returns a single record with the IDs needed by the other tools:

- `music_track_lookup` — By title and artist, or ISRC: album, dates, label, genres,
  BPM, credits (producers, writers, performers), cover, lyrics
- `music_album_lookup` — By title and artist, or UPC: type, original release date,
  label, genres, tracklist, cover, Wikipedia summary, links
- `music_artist_lookup` — By name: biography, origin, genres, studio albums, top
  tracks, similar artists, links
- `music_playlist_build` — From songs, albums, artists or a style: a playlist saved as a
  CSV file

When a name is not found, the closest ones are suggested. For a track, this includes titles
in another alphabet ("Группа крови" for "Gruppa krovi"), or else songs of the artist.
`sources` tells what each catalog answered: when one is down, the others still count.

For an artist, `homonyms` lists the others with the same name. Unusual capitals matter:
"LiSA" is not "LISA". When nothing proves that an artist of MusicBrainz is the one of
Deezer, neither a link nor an album in common, it is left out if the name has homonyms.

To choose one of them, add a genre, a country or some words of its description, in English:
"Jupiter (visual kei)", "Covenant (Sweden)". The `deezer_id` of the list works too. This is
also possible in playlists. If no homonym fits, their descriptions are suggested.

### Playlists
`music_playlist_build` makes dozens of requests, but the assistant only receives the
result. It works in four ways, which can be combined:

- **By songs** (`tracks`), for a theme or a mood: the assistant chooses the songs, and
  the tool finds each one, checks that it is available, and keeps the order. Between
  versions, it takes the original or its radio edit, whichever is the most popular,
  unless you name another one: "Fragma - Toca's Miracle (2008 Inpetto Radio Mix)".
  A very long version gives way to a much shorter one that has the very same title.
  When there is only a remix, a live version or an excerpt, `notes` says so. Songs of an
  artist are also searched under the name of a band, e.g. "Bob Marley & The Wailers".
- **By albums** (`albums`), such as the best ones of a year, 100 at most: the tool takes the
  most popular tracks of each, 2 by default (`tracks_per_album`). It prefers the original
  edition to the deluxe one, unless you name it, and studio versions to the remixes and live
  versions that special editions add. When Deezer has the same album several times, censored
  versions are left out, then the one that people listen to is taken. Lines of a chart can be given as they are:
  "12. Radiohead - OK Computer (1997) (58.20)". An album with the same title by someone else
  is only suggested.
- **By artists** (`artists`): the tool picks popular tracks up to the duration you want,
  without live versions, remixes or duplicates, alternates artists, and can add similar
  ones.
- **By style** (`style`), e.g. "thrash metal" or "city pop": the tool reads 20 public
  Deezer playlists with this name, and picks the artists and songs that several people
  put there. When there are too few, words such as "music" are left out of the name,
  and `notes` tells which name was used.

Similar artists come from open data. ListenBrainz knows which artists are played in the
same sessions, and MusicBrainz knows their genres: the most famous artists do not come
first for everyone, those with nothing in common are left out, and those who share the
genres with the most votes come forward. Deezer answers for
the artists that ListenBrainz hardly knows, or when these services are down.

With a `duration_minutes`, a list of songs or albums that is too long is shortened: the
songs out of the period go first, then the last ones, and `left_out` lists them. Without
it, every song is kept.

`since` and `until` restrict the period, based on the **original** release, as Deezer
often gives the date of a reissue. Years come from MusicBrainz, 50 tracks per request.
The doubtful ones are checked with Genius (with a token), then iTunes (20 per minute at
most). Songs and albums asked for by name are kept even out of the period, and listed.
Otherwise, an old artist's track that nobody could date is replaced, rather than taking a
reissue for a new song.

As many clients give up after a minute, dating stops after about 45 seconds. The playlist
then has the tracks dated so far, and `notes` says to ask again if there are too few: what
was found is in the cache, so the next call goes further. When MusicBrainz is saturated and
leaves the playlist too short, it gets another chance if at least 10 seconds are left.

The CSV file has the ISRC of each track, and can be imported into a streaming account
with services such as TuneMyMusic or Soundiiz. It is written to your music folder
(see `PLAYLIST_DIR`) and never replaces an existing file. This is the only tool that
writes outside of the cache.

### Cache (SQLite)
- `cache_stats` — View cache statistics (entries, size, by service)
- `cache_clear` — Clear cache entries (all or by service)
- `cache_clear_expired` — Remove expired entries only

Responses about a **single item** are cached with an adaptive TTL, based on the age
of the content:

| Content Age | TTL |
|------------|-----|
| > 10 years | 30 days |
| 5-10 years | 7 days |
| 1-5 years | 24 hours |
| < 1 year | 1 hour |
| < 1 month | 15 minutes |

Searches, lists and items without a date use the TTL of their service:

| Service | Default TTL |
|---------|-------------|
| LRCLIB | 30 days |
| MusicBrainz / Cover Art Archive / Wikipedia | 7 days |
| iTunes / Genius / TheAudioDB / ListenBrainz Labs | 24 hours |
| Deezer / Last.fm / ListenBrainz | 1 hour |

Deezer always uses 1 hour, because ranks, fan counts, rights and availability change
even for old releases. ListenBrainz "playing now" and recent listens are never cached.

Data that never changes is cached for each track, whatever the request it came from:
original release years for 90 days (7 days when they are unknown), ISRCs and Deezer
dates for 30 days. A new playlist only asks for the tracks never seen before. The public
playlists that describe a style are cached for 7 days, and what is known of similar
artists for 30 days.

Expired entries are kept for 90 days as a fallback: when an API is down, they are
served with a warning.

### Reliability
- Requests are spaced to respect each API's limits (1 per second for MusicBrainz)
- Timeouts, rate limiting and server errors are retried, up to 4 times, or 8 when the
  server says when to come back (`Retry-After`), as MusicBrainz does under heavy load
- Errors reach the assistant with their cause, never with a URL or a key

### Deezer (no auth required for public data)

Responses are trimmed of image variants, hashes, API links and signed URLs, which make
up most of Deezer's JSON. Use `deezer_get` for the untouched response of any
endpoint, or set `DEEZER_RAW_OUTPUT=true` to disable trimming everywhere. API errors
returned with HTTP 200 are raised explicitly.

Items of lists are shorter still: names, IDs, durations and dates, without links nor
images, which the `*_info` tools provide. `readable` and `explicit_lyrics` only appear
there when a track is unavailable or explicit, and `next_index` is the `index` of the
next page.

#### Normalized tools
- `deezer_search` — Search tracks, albums, artists, playlists, podcasts and
  radios, with `limit`/`index` pagination
- `deezer_track_info` — Normalized track metadata
- `deezer_album_info` — Normalized album metadata, including `track_count`
- `deezer_artist_info` — Normalized artist metadata
- `deezer_artist_top` — Artist's top tracks as a JSON array

#### Atomic tools
- `deezer_artist_albums` — Artist's albums with pagination metadata
- `deezer_artist_related` — Related/similar artists with pagination metadata
- `deezer_artist_playlists` — Playlists associated with an artist
- `deezer_artist_radio` — Tracks from an artist's radio
- `deezer_album_tracks` — Album tracklist with pagination metadata
- `deezer_playlist_info` / `deezer_playlist_tracks` — Playlist metadata and tracks
- `deezer_radio_info` / `deezer_radio_tracks` — Radio metadata and tracks
- `deezer_chart` — All chart categories: tracks, albums, artists, playlists and
  podcasts, globally or for a genre

#### Aggregators
- `deezer_artist_overview` — Combines artist info with selected `top`, `albums`,
  `related`, `playlists` and `radio` resources. Defaults to `top`, `albums` and
  `related`; calls the atomic functions concurrently.
- `deezer_album_overview` — Combines album metadata, tracks and full artist info.
- `deezer_track_overview` — Combines track metadata with full album and artist
  info. Missing relations are returned as `null`.

#### Raw public endpoint access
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
- `/track/isrc:{isrc}`, `/album/upc:{upc}`

Only public read-only **catalog** endpoints are allowed. All user library and
profile endpoints, user search, OAuth endpoints, credentials and redirects are
rejected. Query parameters are limited to `q`, `limit`, `index`, `strict` and
`ordering`; pagination is clamped. Absolute `next` URLs are not accepted as
paths—use `index` for pagination.

### MusicBrainz (no auth required)
- `musicbrainz_search_recordings` / `musicbrainz_search_releases` / `musicbrainz_search_artists` — Search
- `musicbrainz_recording_info` — ISRCs, genres, first releases, full credits
- `musicbrainz_release_info` — One edition of an album: label, barcode, tracklist
- `musicbrainz_release_group_info` — An album, all editions together: type, original date, links
- `musicbrainz_artist_info` — Origin, life span, aliases, genres, external links
- `musicbrainz_artist_discography` — One entry per album, single or EP
- `musicbrainz_lookup_isrc` — Cross-reference tracks by ISRC code

### ListenBrainz (free, open source — MetaBrainz Foundation)
- `listenbrainz_similar_artists` — Artists played in the same sessions
- `listenbrainz_artist_top_recordings` — Most listened recordings of an artist (needs a
  free token since ListenBrainz protects itself from scrapers)
- `listenbrainz_user_stats` — Totals and all-time tops for a user
- `listenbrainz_user_top_artists` / `listenbrainz_user_top_tracks` — User's top by time range
- `listenbrainz_user_playing_now` / `listenbrainz_user_recent_listens` — Live activity
- `listenbrainz_sitewide_top_artists` / `listenbrainz_sitewide_top_tracks` — Global trends
- `listenbrainz_metadata_lookup` — From a name: MBIDs, ISRCs, year, tags, credits
- `listenbrainz_search_recordings` — Fuzzy recording search (Labs)

### Wikipedia (no auth required)
- `wikipedia_artist` / `wikipedia_album` — Introduction in the language of your choice,
  found through the MusicBrainz ID, hence without homonyms

### Cover Art Archive (no auth required)
- `coverart_get` — All images of a release or release group (front, back, booklet...)
- `coverart_front_url` — Direct URL to the front cover (250, 500 or 1200px)

### LRCLIB (no auth required)
- `lrclib_search_lyrics` — Search lyrics; returns matches and their ID
- `lrclib_get_lyrics` — Synchronized (LRC) and plain-text lyrics, by track or ID

### iTunes Search API (no auth required)
- `itunes_search_tracks` / `itunes_search_albums` / `itunes_search_artists` — Search
- `itunes_album_tracks` — All tracks from an album
- `itunes_artist_albums` — Albums from an artist (up to 200)

### TheAudioDB (works with the public test key)
- `theaudiodb_search_artists` / `theaudiodb_artist_info` — Bio, genre, mood, artwork
- `theaudiodb_artist_albums` / `theaudiodb_search_albums` — Artwork, label, review
- `theaudiodb_album_tracks` / `theaudiodb_search_tracks` — Videos, and audio features
  (tempo, key, energy...) for some tracks
- `theaudiodb_artist_videos` — Music videos

### Genius (free token required)
Hidden until `GENIUS_ACCESS_TOKEN` is set. The token also gives playlists more reliable
years, even when these tools are not exposed (see `GROOVE_SERVICES`).
- `genius_search_songs` — Search; returns IDs and lyrics URLs
- `genius_song_info` — Credits by role, and samples, interpolations, covers, remixes
- `genius_song_annotations` — Annotated passages and their explanation
- `genius_artist_info` / `genius_artist_songs` — Artist profile and songs

### Last.fm (paid subscription required since Dec 2026)
Hidden until `LASTFM_API_KEY` is set. ListenBrainz provides similar artists and
charts for free.
- `lastfm_search_tracks` / `lastfm_search_artists` — Search
- `lastfm_track_info` / `lastfm_artist_info` / `lastfm_album_info` — Tags, wiki, stats
- `lastfm_similar_tracks` / `lastfm_similar_artists` — Discover similar music

## Installation

Python 3.12 or later is required. `uvx` downloads and runs the server in one command:

```bash
uvx --from git+https://github.com/berettavexee/groove-mcp groove-mcp
```

The server talks to its client through the standard input and output: started by hand, it
waits in silence. To install it from a copy of the repository:

```bash
git clone https://github.com/berettavexee/groove-mcp
cd groove-mcp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

The command to give to your client is then the full path of `.venv/bin/groove-mcp`.

## Configuration

Everything is optional. Set environment variables, or write them to
`~/.config/groove-mcp/.env` (a `.env` in the current directory is read too, but MCP
clients rarely start servers from the project directory):

```bash
# Tools to expose, by prefix. Default: all those usable with the configured keys.
GROOVE_SERVICES=music

# Genius — free token from https://genius.com/api-clients
GENIUS_ACCESS_TOKEN=your_token_here

# TheAudioDB — personal key, instead of the public test key
THEAUDIODB_API_KEY=your_key_here

# ListenBrainz — token from https://listenbrainz.org/settings/
LISTENBRAINZ_TOKEN=your_token_here

# Last.fm — requires a paid subscription
LASTFM_API_KEY=your_api_key_here

# Return Deezer JSON untouched
DEEZER_RAW_OUTPUT=false

# Where playlists are written. Default: the music folder of your desktop
PLAYLIST_DIR=~/Music

# User-Agent sent to every API, e.g. with a way to contact you
HTTP_USER_AGENT=

# Cache
CACHE_DB_PATH=~/.cache/groove-mcp/cache.db
CACHE_ENABLED=true
```

### Which tools to expose

Many clients load the description of every tool in every conversation: about 36,000
characters with all of them, but only 5,300 with `GROOVE_SERVICES=music`. These four
tools look up tracks, albums and artists, and build playlists, by querying all the
catalogs themselves: **start with them**, and add groups when you miss something, e.g.
`music,deezer,listenbrainz`.

## Usage

### Claude Code

```bash
claude mcp add groove --scope user --env GROOVE_SERVICES=music \
  -- uvx --from git+https://github.com/berettavexee/groove-mcp groove-mcp
```

### Claude Desktop

Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "groove": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/berettavexee/groove-mcp",
        "groove-mcp"
      ],
      "env": {
        "GROOVE_SERVICES": "music"
      }
    }
  }
}
```

### Vibe

```bash
vibe mcp add groove --transport stdio --env GROOVE_SERVICES=music --command uvx \
  --arg=--from --arg=git+https://github.com/berettavexee/groove-mcp --arg=groove-mcp
```

## Development

```bash
# Run tests: offline, on responses recorded from the real APIs
.venv/bin/python -m pytest

# Check that the real APIs still behave as expected
.venv/bin/python -m pytest -m live

# Lint
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

- `http.py` — shared client: rate limiting, retries, cache, safe errors
- `cache.py` — SQLite cache and TTLs
- one module per service, returning plain data or Pydantic models
- `music.py` — lookups merging several services, using `matching.py`
- `playlist.py` — choice and order of the tracks, CSV file
- `server.py` — the tools; `registry.py` turns them into MCP tools

[finding.md](finding.md) tells what was measured, what was changed because of it, and what
was tried without success.

## License

[MIT](LICENSE). This project is not affiliated with any of the services it queries. Their
data stays subject to their own terms.
