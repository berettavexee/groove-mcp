# Technical documentation

How groove-mcp works, its tools and its settings. To install it, see the
[README](../README.md).

## Unified lookups — start here
One call queries several catalogs, matches the results through ISRC or barcode, and
returns a single record with the IDs needed by the other tools:

- `music_track_lookup` — By title and artist, or ISRC: album, dates, label, genres,
  BPM, credits (producers, writers, performers), cover, lyrics
- `music_album_lookup` — By title and artist, or UPC: type, original release date,
  label, genres, tracklist, cover, Wikipedia summary, links
- `music_artist_lookup` — By name: biography, origin, genres, studio albums, EPs, top
  tracks, similar artists, links
- `music_playlist_build` — From songs, albums, artists, a style or the charts: a playlist
  saved as a CSV file

When a name is not found, the closest ones are suggested. For a track, this includes titles
in another alphabet ("Группа крови" for "Gruppa krovi"), or else songs of the artist.
For a track or an album, the name of the artist may have a spelling mistake, unless it has
6 letters or fewer: "Tena" is not "YENA".
`sources` tells what each catalog answered: when one is down, the others still count.

For an artist, `homonyms` lists the others with the same name. Unusual capitals matter:
"LiSA" is not "LISA". When nothing proves that an artist of MusicBrainz is the one of
Deezer, neither a link nor an album in common, it is left out if the name has homonyms.

To choose one of them, add a genre, a country or some words of its description, in English:
"Jupiter (visual kei)", "Covenant (Sweden)". The `deezer_id` of the list works too. This is
also possible in playlists. If no homonym fits, their descriptions are suggested.

MusicBrainz is often saturated. An artist then comes from the next catalog that answers:

1. **ListenBrainz**, with a free token (`LISTENBRAINZ_TOKEN`), at the first request that
   MusicBrainz leaves unanswered. It has a copy of its data on other servers: albums, EPs,
   genres, and the way to the biography, but neither the country nor the aliases. An artist
   is found by a song, and left out unless it has a link to the page on Deezer, or else the
   same name and the same song.
2. **MusicBrainz again**, if ListenBrainz has no token or does not find the artist. After a
   second failure, it is not asked any more.
3. **Deezer**, for the albums and the EPs only. They have a `deezer_id` instead of an
   `mbid`, some live albums and compilations are among them, and the date may be that of a
   reissue.

## Playlists
`music_playlist_build` makes dozens of requests, but the assistant only receives the
result. It works in five ways, which can be combined:

- **By songs** (`tracks`), for a theme or a mood: the assistant chooses the songs, and
  the tool finds each one, checks that it is available, and keeps the order. Between
  versions, it takes the original or its radio edit, whichever is the most popular,
  unless you name another one: "Fragma - Toca's Miracle (2008 Inpetto Radio Mix)".
  A very long version gives way to a much shorter one that has the very same title,
  and a censored version to the original one, even when it is less popular.
  When the search only finds a remix, a live version or an excerpt, the original is looked
  for among the popular tracks of the artist. Without it, `notes` says so. Songs of an
  artist are also searched under the name of a band, e.g. "Bob Marley & The Wailers".
- **By albums** (`albums`), such as the best ones of a year, 100 at most: the tool takes the
  most popular tracks of each, 2 by default (`tracks_per_album`). It prefers the original
  edition to the deluxe one, unless you name it, and studio versions to the remixes and live
  versions that special editions add. When Deezer has the same album several times, censored
  versions are left out, then the one that people listen to is taken. Lines of a chart can be given as they are:
  "12. Radiohead - OK Computer (1997) (58.20)". The year only matters for an album named
  after its artist, who may have several: "Weezer - Weezer (1994)" is the blue one. An album
  with the same title by someone else is only suggested.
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

- **By charts** (`chart`), with a country code such as "fr", or "world": the tool merges the
  charts of the day of Spotify (through kworb) and Apple Music, and Shazam for the world. A
  song near the top of a chart stays there, and those that several charts have come
  forward. If a service is down, the others are enough, and `notes` names those used.
  Songs keep the order of the charts, without the Christmas songs. `chart_tracks` asks for
  an exact number of them, e.g. 20 for a top 20: the next ones replace those that Deezer
  does not have in this country, which `notes` lists with their ranks. They then come
  after the albums. Otherwise they fill the duration, or half of it with artists or a
  style. No key is needed, and MusicBrainz is only asked with a period.

  Outside Japan, Deezer has "Lilac" for "ライラック". For the charts of a country, iTunes gives
  the Latin titles of the songs of Apple Music in a single request. If there are some, it is
  also asked about the first 10 songs that only Spotify has. A Latin title must be the same
  on Deezer.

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

With `import_to`, e.g. "Deezer", "Spotify" or "Apple Music", the answer also has a link to
[Soundiiz](https://soundiiz.com), where you confirm the import into your account: there is
no file to load. No key is needed, and the free plan of Soundiiz is enough.

- This is never done by default, because the name of the playlist, its songs and their ISRCs
  are then sent to Soundiiz.
- A link is valid for 24 hours and holds 200 tracks: longer playlists have several links.
- When Soundiiz does not know the service, you choose it on the page. When it does not
  answer, `notes` says so and the CSV file can still be imported.

## Tools of each service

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

### AcousticBrainz (no auth required)
Audio features analyzed from the recording with Essentia, keyed by MusicBrainz
recording ID. One request per second, enforced; answers never change, so they are
cached forever, for each recording. Up to 25 recordings per query with
`acousticbrainz_features`.
- `acousticbrainz_high_level` — Classifiers with their probability: danceability, mood
  (happy, sad, aggressive...), genre (four taxonomies), voice/instrumental, timbre, dance
  style, gender; plus the analyzed file's tags (artist, title, album, length)
- `acousticbrainz_low_level` — Rhythm (BPM, beats, onset rate), tonal (key, chords,
  tuning) and the scalar descriptors (loudness, dissonance, dynamic complexity...)
- `acousticbrainz_features` — Both, compact, for a list of recordings (100 at most);
  recordings without data are in `missing`, and those of a failed query in `unanswered`

### Apple Music charts (public RSS feeds, no auth required)
Daily most-played charts per country, from Apple's public feeds.
- `apple_chart_songs` — Most-played songs of a country: artist, Apple Music URL,
  artwork, release date, genres, advisory rating
- `apple_chart_albums` — Most-played albums of a country

### Shazam (no auth required)
Shazam's own endpoints, no key: the world chart as CSV, and track details as JSON.
Only the world charts are still served this way; per-country and per-city CSV paths
answer 404.
- `shazam_chart` — World top 200, overall or per genre (e.g. "pop", "k-pop")
- `shazam_track` — By Shazam track id: title, artist, ISRC, genres, cover, and
  Spotify/Deezer/Apple Music/YouTube links when Shazam has them

### kworb (no auth required)
kworb.net publishes the charts it scrapes from the services, per country, daily or
weekly. No API: the HTML tables are parsed. Entries carry ranks, peak, days or weeks on
chart, and the page's unit — streams on Spotify pages, points on Apple Music pages. The
charts of a country on Apple Music only have ranks.
- `kworb_spotify_chart` — Spotify chart of a country: `daily`, `weekly`,
  `daily_totals`, `weekly_totals`
- `kworb_apple_chart` — Apple Music songs chart, worldwide or of a country

### Internet Archive (no auth required)
archive.org's public search and metadata APIs; the Live Music Archive (collection
`etree`) holds concert recordings with setlists, taper and source.
- `archiveorg_search` — Search items, `etree` by default; the query is archive.org
  syntax, e.g. 'creator:"Grateful Dead" AND date:1977*'
- `archiveorg_item` — Full metadata of one item: date, venue, source, taper, setlist...

### AniList (GraphQL, no auth required)
Anime and manga metadata. 30 requests per minute without a key, enforced.
- `anilist_search` — Search ANIME or MANGA: titles, score, genres, studios
- `anilist_media` — One entry by id, with staff and relations (sequels, adaptations...)

### VocaDB (no auth required)
The Vocaloid/UTAU community database: songs with artists, ratings and PV links.
- `vocadb_search_songs` — Search songs by title, even partial; best rated first
- `vocadb_search_artists` — Search artists (producers, singers, circles)

### IMSLP (MediaWiki API, no auth required)
Public-domain sheet music library. One request per second, as MediaWiki asks.
- `imslp_search` — Search works, with their scores, or composers; `kind` is "work" or
  "composer"

### Radio Browser (no auth required)
The community directory of 50,000+ internet radio stations.
- `radiobrowser_search_stations` — By name, tag or country; stream URL, homepage,
  votes, codec

### Fanart.tv (free personal API key required)
Hidden until `FANARTTV_API_KEY` is set. Community artwork keyed by MusicBrainz IDs,
like the Cover Art Archive but with artist logos, backgrounds and CD art. With a
personal key, new images appear after a 2-day delay.
- `fanarttv_artist` — Artist thumbs, backgrounds, HD/standard logos, clearart,
  banner, each with URL, language and likes
- `fanarttv_album` — Per release of a release group: album covers and CD art

### Discogs (free personal access token required)
Hidden until `DISCOGS_TOKEN` is set (https://www.discogs.com/settings/developers).
60 authenticated requests per minute, enforced. A release is one pressing, and a master
the album whatever its pressing; each has its own IDs.
- `discogs_search` — Database search by text or by barcode (UPC/EAN);
  `type` is "release", "master", "artist" or "label"
- `discogs_release` — One pressing: labels and catalog numbers, formats, tracklist with
  the artists and credits of each track, credits by role, images, barcode, master id
- `discogs_master` — An album: year of the first pressing, genres, tracklist, main release
- `discogs_artist` — Profile, images, members, aliases, external URLs

### MusicBrainz ratings
- `musicbrainz_ratings` — Community rating (0-5, vote count) of a recording, release
  group, artist, work or label; `inc=ratings` needs no auth. Releases have no rating

### ListenBrainz similar recordings
- `listenbrainz_similar_recordings` — Track-level similarity from shared listening
  sessions, complementing `listenbrainz_similar_artists`

## Configuration

Everything is optional. Set environment variables, or write them to
`~/.config/groove-mcp/.env` (a `.env` in the current directory is read too, but MCP
clients rarely start servers from the project directory):

```bash
# Tools to expose, by prefix. Default: all those usable with the configured keys.
GROOVE_SERVICES=music

# Genius — free token from https://genius.com/api-clients
GENIUS_ACCESS_TOKEN=your_token_here

# Fanart.tv — free personal key from https://fanart.tv/get-an-api-key
FANARTTV_API_KEY=your_key_here

# Discogs — personal access token from https://www.discogs.com/settings/developers
DISCOGS_TOKEN=your_token_here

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
# Size in megabytes, 0 for no limit
CACHE_MAX_MB=200
```

### Which tools to expose

Many clients load the description of every tool in every conversation: about 40,000
characters with all of them, but only 6,400 with `GROOVE_SERVICES=music`. These four
tools look up tracks, albums and artists, and build playlists, by querying all the
catalogs themselves: **start with them**, and add groups when you miss something, e.g.
`music,deezer,listenbrainz`.

## Cache (SQLite)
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
| MusicBrainz / Cover Art Archive / Wikipedia / Fanart.tv / IMSLP / Discogs | 7 days |
| Deezer / iTunes / Genius / TheAudioDB / ListenBrainz Labs | 24 hours |
| Internet Archive / AniList / VocaDB / Radio Browser | 24 hours |
| Last.fm / ListenBrainz | 1 hour |
| Charts of Apple Music, Shazam and kworb | Until midnight, local time |

Deezer always uses 24 hours, because ranks, fan counts, rights and availability change
even for old releases, or 1 hour when nothing was found, as it may have just been
released. A Shazam track is kept for 24 hours. ListenBrainz "playing now" and recent
listens are never cached.

A chart is thus the same all day long, and is asked for again the next day.

An error is never cached, even when an API returns it with HTTP 200, nor is a page without
the chart that was asked for.

Data that hardly ever changes is cached for each track, whatever the request it came
from. A new playlist only asks for the tracks never seen before:

| Data | TTL |
|------|-----|
| ISRC and Deezer date | None: they never expire |
| Audio features of AcousticBrainz | None: they never expire |
| Recording that AcousticBrainz does not know | 30 days |
| Original release year | 1 year, as catalogs correct their mistakes |
| Original release year that no one knows yet | 7 days |
| What is known of similar artists and recordings | 30 days |
| Public playlists that describe a style | 7 days |

Expired entries are kept for 90 days as a fallback. When an API is down or saturated, it
is asked only once, then they are served with a warning.

The cache is limited to 200 MB (`CACHE_MAX_MB`). Beyond that, the entries that expire
first are dropped first: old lists go before release years, and ISRCs go last. 100,000
tracks take about 50 MB.

## Reliability
- Requests are spaced to respect each API's limits (1 per second for MusicBrainz)
- Timeouts, rate limiting and server errors are retried, up to 4 times, or 8 when the
  server says when to come back (`Retry-After`), as MusicBrainz does under heavy load.
  There is a single attempt when the cache has an expired answer to serve instead
- Errors reach the assistant with their cause, never with a URL or a key

## Development

To install it from a copy of the repository:

```bash
git clone https://github.com/berettavexee/groove-mcp
cd groove-mcp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

The command to give to your client is then the full path of `.venv/bin/groove-mcp`.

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
- `soundiiz.py` — links to import a playlist into a streaming account
- `server.py` — the tools; `registry.py` turns them into MCP tools

[finding.md](../finding.md) tells what was measured, what was changed because of it, and what
was tried without success.
