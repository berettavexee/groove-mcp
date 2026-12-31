<div align="center">

<img src="assets/mascot.png" alt="The groove-mcp mascot: a long-haired dude in a cardigan, sitting cross-legged with headphones around his neck" width="340">

# groove-mcp

**Your AI assistant knows music. Now it can check its facts, and make you a playlist.**

*It's 4 am, you're a bit drunk, and you need a sick playlist around that Vietnamese K-pop
singer who lives in the US. You know, the one whose name you forgot. groove-mcp has your
back.*

[![CI](https://github.com/berettavexee/groove-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/berettavexee/groove-mcp/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

</div>

groove-mcp is an [MCP](https://modelcontextprotocol.io) server for music metadata. It
merges **Deezer**, **MusicBrainz**, **ListenBrainz**, **Cover Art Archive**, **iTunes**,
**LRCLIB**, **TheAudioDB**, **AcousticBrainz**, **Wikipedia**, **Apple Music charts**,
**Shazam**, **kworb**, **Internet Archive**, **AniList**, **VocaDB**, **IMSLP** and
**Radio Browser**, plus **Genius**, **Last.fm**, **Fanart.tv** and **Discogs** with a
key.

- **One question, one answer.** A single call queries several catalogs, matches the
  results, and returns one record: album, original date, label, genres, credits, cover.
- **From a request to your streaming account.** Songs, albums, artists, a style or the hits
  of the day become a playlist, and a [Soundiiz](https://soundiiz.com) link brings it
  [into Deezer, Spotify and others](#into-your-streaming-account).
- **Light on tokens.** Dozens of requests are made, compared and sorted on your computer.
  The assistant makes one call, and reads a short answer.
- **No account needed.** Everything but Genius and Last.fm works without any key.
- **Easy on the services, and better with use.** People come back to the same artists,
  albums and styles: what was already found is kept on your computer, and what never
  changes is not asked again. When a catalog is down, the others still answer.

## Why not just ask the assistant?

> *"Yeah, well, that's just, like, your assistant's opinion, man."*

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

## Light on tokens, and on the model

> *The Dude abides. You don't need a PhD to press play.*

An assistant reads everything that its tools return, which costs tokens, time and
attention. groove-mcp does the legwork on your computer, without any AI: it searches,
compares, checks and sorts, then returns the result only.

| You ask for | Requests made | Data received | What the assistant reads |
|---|---|---|---|
| All about a song | 7 | 136 kB | 2.2 kB |
| All about an artist | 15 | 95 kB | 5.6 kB |
| A playlist from 25 albums | 52 | 443 kB | 2.0 kB |
| An hour of city pop | 29 | 2.9 MB | 0.7 kB |

*Measured on 2026-12-30, with an empty cache. Each line is a single call for the assistant.*

- **Few tools to describe.** Many clients load the description of every tool in every
  conversation. With `GROOVE_SERVICES=music`, there are only four.
- **Less to get wrong.** The model does not have to chain searches, compare versions of a
  song or copy identifiers. When something is not found, the answer suggests what to ask
  for instead.

A small model is therefore often enough. The same seven requests were given three times to
three Claude models, with groove-mcp as their only tools:

| Request | Opus 5.6 | Sonnet 5.6 | Haiku 5.5 |
|---|---|---|---|
| Credits, artists with the same name, a song that does not exist | 9 right of 9 | 9 of 9 | 9 of 9 |
| Playlist from a style, or from artists and a period | 6 right of 6 | 6 of 6 | 6 of 6 |
| Playlist from 15 albums, one of them not on Deezer | 14 found | 14 found | 13 found |
| 15 French songs about rain | On topic | On topic | Mostly off topic |
| Average cost of a request | $0.034 | $0.018 | $0.001 |

- **Haiku is enough for facts, and for playlists from artists, albums or a style.** It
  repeats what the catalogs say, where the larger models question a doubtful year or
  credit, and it reports what is missing instead of trying again.
- **For a theme or a mood, take a larger model.** The model chooses the songs itself, so it
  has to know them. Haiku did not, and said so.

*Measured on 2026-12-30, at the list prices of the API. A few runs show a trend, not a
precise score.*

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

- *The same playlist, with a link to import it into Deezer.*
- *The top 20 in Japan today, with a link to import it into Deezer.*
- *A two-hour playlist of Eurodance hits released between 1992 and 1998.*
- *Here are my favorite albums of the year: make a playlist with two songs of each.*
- *Who produced "Bitter Sweet Symphony", and which orchestra plays on it?*
- *Which artists are similar to Indochine?*

See [Installation](#installation) for the other clients, and
[Configuration](#configuration) for the keys and the choice of the tools.

## What it can do

| Tool | From | You get |
|---|---|---|
| `music_track_lookup` | Title and artist, or ISRC | Album, dates, label, genres, BPM, credits, cover, lyrics |
| `music_album_lookup` | Title and artist, or barcode | Type, original date, label, genres, tracklist, cover, summary |
| `music_artist_lookup` | Name | Biography, origin, genres, albums, top tracks, similar artists |
| `music_playlist_build` | Songs, albums, artists, a style or the charts of a country | A playlist, saved as a CSV file, and a link to import it if you ask |

Playlists can be made in five ways, which can be combined:

- **By songs**, for a theme or a mood: the assistant chooses them, the tool finds and checks
  each one.
- **By albums**, such as the best ones of a year: the most popular tracks of each, from the
  original edition.
- **By artists**: their popular tracks, and those of similar artists if you want.
- **By style**, e.g. "thrash metal" or "city pop": what people put in their public playlists.
- **By charts**, e.g. the top 20 of the day in France, in Japan or in the world: Spotify and
  Apple Music in one, plus Shazam for the world. You get the number of songs you ask for:
  those that Deezer does not have are replaced by the next ones. Japanese and Korean songs
  are found by their Latin titles.

Whatever the way, a censored version is never chosen when Deezer has the original one.

You can also set a duration, a period based on the *original* release dates, and artists to
leave out.

About seventy more tools give access to each catalog separately. They are described, along
with the way playlists are made, in the [technical documentation](docs/technical.md).

## Into your streaming account

Say where you want the playlist:

> *Make me a 30-minute city pop playlist, with a link to import it into Deezer.*

groove-mcp sends it to [Soundiiz](https://soundiiz.com), which copies playlists between
streaming services, and the assistant gives you a link. Open it within 24 hours, sign in to
your streaming service and confirm: groove-mcp never has access to your account.

- **The right recordings.** Tracks are sent with their ISRC. In a test with Deezer, a
  playlist of 190 tracks arrived complete, with the same recordings in the same order.
- **Deezer, Spotify, Apple Music, YouTube Music and others.** If Soundiiz does not know the
  name of your service, you choose it on the page.
- **No key, and nothing to pay.** The free plan of Soundiiz is enough. A link holds 200
  tracks: a longer playlist comes with several.
- **Only if you ask.** The name of the playlist and its songs are sent to Soundiiz only when
  you want a link. Otherwise you have the CSV file, which stays on your computer and which
  services such as TuneMyMusic can import.

## Installation

Python 3.12 or later is required, and [uv](https://docs.astral.sh/uv/) for the commands
below: `uvx` downloads and runs the server. For Claude Code, see [Quick start](#quick-start).
You can also install it [from a copy of the repository](docs/technical.md#development).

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

## Configuration

Everything is optional. Set environment variables, or write them to
`~/.config/groove-mcp/.env`. The most useful ones:

```bash
# Tools to expose, by prefix. Default: all those usable with the configured keys.
GROOVE_SERVICES=music

# Genius — free token from https://genius.com/api-clients, for more reliable years
GENIUS_ACCESS_TOKEN=your_token_here

# Fanart.tv — free personal key from https://fanart.tv/get-an-api-key, for artwork
FANARTTV_API_KEY=your_key_here

# Discogs — personal access token from https://www.discogs.com/settings/developers
DISCOGS_TOKEN=your_token_here

# Where playlists are written. Default: the music folder of your desktop
PLAYLIST_DIR=~/Music
```

Start with `GROOVE_SERVICES=music`, and add groups when you miss something, e.g.
`music,deezer,listenbrainz`. See [all the settings](docs/technical.md#configuration).

## Going further

- [Technical documentation](docs/technical.md): all the tools, how playlists are made,
  settings, cache, development
- [Findings](finding.md): what was measured, what was changed because of it, and what was
  tried without success

## Support the open data

groove-mcp relies on the open data of [MetaBrainz](https://metabrainz.org), a non-profit. If
you find it useful, consider [supporting them](https://metabrainz.org/donate).

## License

[MIT](LICENSE). This project is not affiliated with any of the services it queries. Their
data stays subject to their own terms.
