# Findings

Results of the tests and explorations made on groove-mcp on 2026-12-29: what was
measured, what was changed, and what was tried without success.

The work is in these commits, and in the one that added "Choosing a homonym":

| Commit | Content |
|---|---|
| `5f3793d` | Time limit for dates; repeated, overlong and Christmas songs |
| `d31291e` | Faster playlists for a period |
| `5a4e912` | Similar artists sorted by the votes of their genres |
| `3cfd1d6` | Suggestions for the titles that are not found |
| `5219bfb` | The usual version of the songs spelt in two ways |
| `8b24d05` | Another chance for MusicBrainz; songs used twice |
| `4c1ab39`, `e4b5d71` | Artists with the same name are not mixed up |

At the last commit, 531 offline tests and 30 tests on the real APIs pass.

## Summary

- **MusicBrainz is the bottleneck.** It was saturated (HTTP 503) for most of the day. Its
  waits, then the slowest answers of Genius, explain most of the time of a playlist
  restricted to a period. Deezer is fast.
- **Votes make the genres of MusicBrainz usable.** Tags are many and noisy, but wrong ones
  rarely have more than one vote. Counting votes improves similar artists by about 6 %.
- **Smarter uses of the genres add nothing measurable to the votes**: rarity, merged
  spellings, families of sub-genres, and the genres of the closest artists.
- **Deezer already knows many transcriptions**, but only when it is asked for the title
  alone: "Gruppa krovi" finds "Группа крови", but not when "Kino" is added.
- **Checking a rule on many artists or songs pays off.** Three rules that looked right on
  one example were wrong on others (Indochine, "Purple Rain", "White Silent Night").

## 1. Time taken by playlists

### Playlists for a period

Request: artists similar to Indochine, 60 minutes, since 2010. Runs are listed in order.

| Version | Cache | Time | Result | Remarks |
|---|---|---|---|---|
| Before | empty | 50.1 s | 15 tracks, 58:45 | |
| Before | older copy | 69.8 s | 13 tracks, 55:32 | Another test ran at the same time |
| Time limit | empty | 40.3 s | 15 tracks, 58:45 | |
| Time limit | second call | 45.4 s | 14 tracks, 59:23 | Stopped by the limit |
| Parallel work | empty | 25.2 s | 11 tracks, 47:46 | MusicBrainz down: too short, and `notes` says so |
| Parallel work | second call | 13.7 s | 14 tracks, 58:53 | MusicBrainz answered well |
| Parallel work | empty | 44.3 s | 15 tracks, 1:01:56 | About 19 s spent waiting for MusicBrainz |

These times are **not strictly comparable**: each run met a different state of
MusicBrainz, and there is one run for each line. A second call may also have other similar
artists than the first one, when MusicBrainz failed the first time.

**Why it was slow.** The former limit of 30 s was only checked between two rounds of
dating, and a round could last much longer. Within a round, Deezer, MusicBrainz, Genius
and iTunes waited for each other.

**What was done**

- The limit (45 s) applies to each request. Answers received in time are used and cached,
  which a timeout around the whole block would lose. At least 15 s are left for dating,
  so the total may slightly exceed 45 s after a slow start.
- MusicBrainz gets at most half of the time left, so that the others can answer.
- Genius is asked about the songs of old artists while Deezer and MusicBrainz answer. They
  were always checked with Genius, so this costs no extra request. In the last run above,
  the overlap of the steps saved about 13.7 s.
- The years already in the cache are read for all the candidates before the choice. The
  gain of this change alone was not measured.

### Another chance for MusicBrainz

When MusicBrainz failed once, it was not asked again for that playlist, and the undated
songs of old artists were left out. This explains the playlist of 47 minutes above.

It now has another chance when the playlist is shorter than 90 % of what was asked, and at
least 10 s are left. If it answers, the songs left out are considered again, and those
dated without it are dated again. A playlist that is long enough does not wait.

Indochine and 5 similar artists since 2010, 60 minutes, with an empty cache and the first 4
requests of years made to fail (one run each):

| Version | Time | Result |
|---|---|---|
| Before | 25.8 s | 12 tracks, 50:27 |
| Another chance | 40.0 s | 15 tracks, 1:02:00 |

The price is time: when MusicBrainz stays down, a short playlist takes longer for nothing.

### Speed of each service

| Service | Observation |
|---|---|
| MusicBrainz | Often 503. Up to 8 attempts for one request, 8 to 12 s in total |
| Genius | 24 searches in 6.9 s. Latency: 0.4 s at best, 0.9 s median, 6.4 s at worst |
| iTunes | Fast, but about 20 requests per minute at most |
| Deezer | 35 requests in less than 4 s |

### Serving expired data first

Idea: answer at once with the expired entries of the cache, and refresh them later.

- In a cache 4 days old, 1068 of the 1586 Deezer entries were expired, but almost none of
  MusicBrainz, Genius and ListenBrainz (iTunes: all 28).
- With this cache, a playlist of 2 hours without a period took 3.8 s and 35 requests, all
  to Deezer.

**Not done**: it would save 3 s at most, and could offer tracks that were withdrawn.
Expired data already serves as a fallback when a service is down.

### How long to keep what is cached

Checked on 2026-12-30, after the question: could what never changes be limited by size
rather than by time?

- **ISRCs and dates do not change.** Of 130 tracks asked again to Deezer after 1 to 6 days,
  none had another ISRC, date, title or duration.
- **Ranks change slowly.** They were the same after a day for 12 tracks of 13. After 3 to 6
  days, half of the 117 tracks had moved by less than 2.7 %, and one in ten by over 19 %.
- **The top of an artist changes a little every day**: after a day, 82 % of the first 10
  tracks were the same (42 artists).
- **Invariants are tiny.** Of the 35 MB of a cache 6 days old, about 28 MB were lists of
  Deezer, valid for an hour then kept as a fallback.
- **A saturated MusicBrainz was asked 8 times**, for about 21 s, before the expired answer
  was served. It is now asked once.

Requests made again by the same six calls (a song, an album, an artist and three
playlists), simulated on the same cache by moving the clock:

| Later | Before | Now |
|---|---|---|
| 2 hours | 91 | 3 |
| 2 days | 91 | 91 |
| 10 days | 122 | 122 |
| 40 days | 440 | 132 |
| 100 days | 462 | 132 |

The price: a playlist from the same artists made twice in a day varies less. And the cache
does nothing for an artist never asked before, for whom MusicBrainz is still the slowest.

## 2. Choice of the tracks

Checked on the 17,486 Deezer tracks of the cache, and on 12 playlists built earlier.

### Repeated songs

"Luvstruck", "Luvstruck 2005 (Klubbheads 2005 Radio Mix)" and "Luvstruck 2010 (Marco V
Revixed)" were three songs of the same playlist. A year at the end of a title, or a
version after a dash, is now ignored when comparing the songs **of the same artist**.

- 17 groups of titles are newly merged in the cache. All of them are versions of the same
  song, with no false positive.
- Titles such as "1999" are left alone. Between artists, the year still counts: "Disco
  2000" is not the "Disco" of someone else.

### Overlong versions

"Turn the Tide" by Sylver was taken in 8:00, although a version of 4:06 exists.

| Rule | Songs checked | Changed |
|---|---|---|
| Lower the popularity of long versions | 22 | Sylver, but also "Purple Rain", "Around the World" and "Born Slippy" |
| Prefer a much shorter version **with the very same title** | 36 | Sylver, and "Papa Was a Rollin' Stone" (11:46 to 5:07) |

The second rule was kept. When the short version is named "Radio Edit" or "Single Edit",
the long one is the original. When both have the same title, the long one is an extended
mix that does not say so. The short one must last at most 70 % of the long one, and have at
least 60 % of its popularity.

### One song, two spellings

"The Verve - Bittersweet Symfony" gave a live version. The typo was not the cause: Deezer
writes "Bitter Sweet" for the studio version and "Bittersweet" for this live one, and only
the titles closest to the request were compared.

- **Typos are harmless.** Of 120 real songs with one mistake added, 118 gave the same
  version, 2 were not found, and none gave another version.
- **Spaces are not.** Of 13,573 cached tracks, 6 songs are spelt with and without a space
  (or an apostrophe). For 3 of them, one spelling gave a live version although the usual
  one exists: The Verve, Powerwolf and Chic.

Titles that only differ by their spaces are now equally close to the request. This fixes
the 3 songs, and changes none of the 120 others. Two wider rules were dropped: tolerating
more differences could mix "White Christmas Pt. 1" and "Pt. 2", and ignoring spaces in all
the comparisons loses right matches at the threshold of 0.9 used to date songs.

The same songs were also used twice in a playlist: "Mimimi" and "Mi Mi Mi", or "9Pm (Till I
Come)" and "9 Pm - Till I Come". Spaces are now ignored there too, and a subtitle after a
dash is recognized when another title has it in brackets. On 13,879 cached tracks, the
second rule merges 4 more pairs: three are the same song, the last one two mixes of a
piece for ballet lessons. "9 PM - Till I come >The U.K. Mixes<" still counts as another.

### Christmas songs

"Santa Baby" passed the filter. With more of the usual titles, it finds 4 more songs in
the cache, all of them right. A first version also removed "White Silent Night" by Shazna:
"silent night" now only counts at the beginning of a title or of an album.

### Tempo

Idea: order the tracks by tempo. **Not done**: Deezer gives a BPM of 0 for 3 of the 5 hits
checked.

## 3. Similar artists

### The problem

For Daft Punk, the similar artists included Lorde, Ariana Grande and Kendrick Lamar. One
genre in common was enough to be accepted, however vague ("pop") or doubtful: "house" has
2 votes for Kendrick Lamar.

| Artist | Tags with the most votes |
|---|---|
| Daft Punk | electronic 42, house 22, french house 20 |
| Kendrick Lamar | hip hop 18, conscious hip hop 14, jazz rap 12 |
| Ariana Grande | pop 21, r&b 6, dance-pop 4 |
| Kavinsky | synthwave 6, synth-pop 3, electro house 3 |
| Téléphone | rock 2, french 2, rock français 1 |

### How messy the tags are

Among 1077 artists:

- 1481 distinct tags, 786 of which are used for one artist only
- 46 groups of spellings, such as "synth-pop", "synthpop" and "synth pop"
- 13 possible typos found automatically, such as "psychedellic rock". Some are not typos:
  "bitpop" and "britpop" are different genres
- 75 kinds of metal
- The most common tags say little: pop (283 artists), electronic (264), rock (251)

### Method

- 36 artists of varied styles, with up to 50 similar artists each, from ListenBrainz.
- Reference: the similar artists of Deezer, 20 per artist. Bob Marley has none there, which
  leaves 35 artists.
- Score: nDCG on the first 15 artists. 1 means that the first ones are all in the list of
  Deezer.
- The interval is a 95 % bootstrap over the artists.

### Results

The score was 0.453 before any change.

| Rule | Score | Gain | 95 % interval | Better | Worse |
|---|---|---|---|---|---|
| **Votes only (kept)** | **0.479** | **+0.027** | **+0.009 to +0.046** | **20** | **9** |
| Votes + spellings and families of sub-genres | 0.479 | +0.027 | +0.011 to +0.044 | 20 | 8 |
| Votes + rarity among all artists | 0.478 | +0.025 | +0.007 to +0.044 | 20 | 12 |
| Votes + rarity among close artists | 0.476 | +0.024 | 0.000 to +0.045 | 19 | 14 |
| Votes + genres of the 10 closest artists | 0.477 | +0.024 | +0.007 to +0.043 | 20 | 6 |
| Votes + families + rarity among all artists | 0.470 | +0.017 | 0.000 to +0.035 | 17 | 14 |
| Votes + families + genres of the closest | 0.475 | +0.022 | +0.006 to +0.040 | 16 | 7 |

What this shows:

- Counting votes is a real gain, but a modest one (about 6 %).
- The other ideas cannot be told apart from the votes alone. The simplest rule was kept.
- Rarity among the close artists has the most regressions. A likely reason is that the
  genre shared by a whole scene, such as "hip hop" for Kendrick Lamar, loses its weight.
- The genres of the closest artists give the fewest regressions (6 instead of 9). This is
  the first idea to try again, with more artists.

Two other approaches were compared by eye only:

- **Genres without their votes**: good for Daft Punk, bad for Indochine, which lost
  Téléphone, Noir Désir and Les Rita Mitsouko to Francis Cabrel and Bénabar.
- **Removing the artists whose genres differ too much**: too harsh. Nouvelle Vague lost
  Thievery Corporation, Air and Zero 7.

### Effect on real playlists

- **Daft Punk**: The Chemical Brothers, Kavinsky and Avicii replace Kendrick Lamar, Ariana
  Grande and Julian Casablancas among the first 10, and Justice goes from 10th to 4th. Todd
  Edwards is still first, and Lorde and The Weeknd are still there.
- **Indochine**: Téléphone, Daniel Balavoine, Renaud, Alain Bashung, Matmatah, Louise
  Attaque, Les Rita Mitsouko, Mickey 3D, Saez, Calogero.

### Limits of this measure

- Deezer is a reference, not the truth: it has its own biases.
- The settings (8 reliable votes, 0.15, 6 ranks) were chosen on the same 36 artists. Other
  values of the last two gave close scores. The first one was not varied.
- Results for artists with few votes hardly change, by design.

## 4. Titles that are not found

Of 24 difficult titles (transcriptions, typos, wrong artists, two invented songs), 13 were
found and 5 had suggestions. The 6 others had none: the two invented ones, and four
transcriptions.

What the services know of transcriptions, without MusicBrainz:

| Asked | Deezer, title only | ListenBrainz | Genius |
|---|---|---|---|
| Kino - Gruppa krovi | Группа крови, Кино | Группа крови, Кино | a romanized page |
| Kino - Zvezda po imeni Solntse | another artist | Звезда по имени Солнце, Кино | a romanized page |
| Zemfira - Iskala | nothing | Искала, Zемфира | nothing |
| Janne Da Arc - Gekkouka | other artists | only "Gekkouka" | only "Gekkouka" |

MusicBrainz knew neither of the Kino songs nor the one of Zemfira by these names.

When nothing looks like a title, the server now asks ListenBrainz, then Deezer for the
title alone, and lists the popular songs of the artist, those in another alphabet first.
Nothing is chosen on its own, as a transcription cannot be verified. Results:

- The right track is the first suggestion for both Kino songs and for Zemfira.
- No service links "Gekkouka" to 月光花, but it is the first song listed for Janne Da Arc.
- For a song that Radiohead never made, the real songs of Radiohead are listed.
- "Title - Artist", the wrong way round, now suggests the right song.
- The search takes 8 s at most, after that of the other tracks. A list of 119 songs, of
  which 4 were hard to find, took 18.8 s with an empty cache.

Limits: a homonym hides an artist (Deezer has a French "Kino"), so its songs are left out
when a transcription is found. Without an artist, "Gruppa krovi" still gives a cover.

## 5. Homonyms

Looking for "LiSA", a Japanese singer, gave her biography and her albums with the photo, the
fans and the songs of LISA, of BLACKPINK. Each catalog was searched by name on its own, and
nothing told that the answers were about two people. With "LISA", the result was only right
because MusicBrainz was down.

Similar artists had the same defect: those of LISA would have come from the Japanese singer.

**Measure.** 100 artists of real playlists, taken at random:

- MusicBrainz knows the Deezer page of 83 of them, in 2 requests.
- For 82 of these, a search by name also gave an artist. It was someone else for 2: Jupiter
  (a Romanian singer instead of a visual kei band) and Havok (a Swedish band instead of the
  American one).

**What was done**

- MusicBrainz is asked who has the page found on Deezer, up to 50 pages at once. When two
  artists share a page, as both Nirvana do, the one with the most votes is taken.
- When the page is unknown, an artist found by name is refused if it has another page, or
  if the name has homonyms and there is no album in common. A first version only gave a
  warning: "Jupiter", a classical ensemble, was then described as a Finnish group.
- MusicBrainz may not answer about the page, but still find the artist by name: then the
  link of this artist is compared with the page. The first version refused any artist who
  had a link, even the right one. A test in real conditions showed it, with "LiSA".
- On Deezer, unusual capitals count: "LiSA" is the singer, "Lisa" and "LISA" the most
  followed. Pages with 100 times fewer fans are ignored.
- On Genius, the artist has to be the one of its most popular song on Deezer.

**Checked on the real services**: LISA, LiSA, Covenant (Swedish futurepop), The Kovenant
(Norwegian black metal, formerly Covenant), Havok, Jupiter and Nirvana each have their own
sheet, and the similar artists of LISA, Havok, Jupiter and Covenant fit them.

**Choosing a homonym.** Both Jupiter have the very same name: only a description can tell
them apart. "Jupiter (visual kei)" is compared with what a single search on MusicBrainz tells
of each homonym: description, country, area, tags and aliases.

| Asked for | Found on Deezer |
|---|---|
| Jupiter (visual kei) | Jupiter, 114 fans, instead of the ensemble with 827 |
| Covenant (black metal) | The Kovenant |
| Lisa (Japan) / Lisa (BLACKPINK) | LiSA / LISA |
| Nirvana (60s band) | Nirvana (UK) |
| Kino (Кино) | Кино |
| Havok (Swedish) | Nothing: it has no page of its own |
| Jupiter (reggae) | Nothing: the known descriptions are suggested |

- Some names do have brackets, such as "Olly Alexander (Years & Years)" or "Nirvana (UK)".
  A page with this very name comes first.
- MusicBrainz links both Nirvana to the page of the famous one. This page is refused for the
  other, whose own page was found through an album in common.
- The homonyms that were not chosen have to be kept out of the similar artists: the
  electronic Covenant came back in a playlist around The Kovenant.

**Limits.** Choosing a homonym needs MusicBrainz: when it is down, an error is returned
rather than the wrong artist. An artist whose page is unknown to MusicBrainz is still found
by name for the similar artists of a playlist. The homonyms known by MusicBrainz are missing
from the sheet when it does not answer within 6 s.

## 6. Lessons for the code

- **Changing the format of a cached value removes its fallback.** The first version of the
  votes used new cache keys. When MusicBrainz was down, no genre was left, and Paul
  Williams and Panda Bear came back in the Daft Punk playlist. Old entries are now used
  until MusicBrainz answers.
- **Simulated pauses add up in the tests.** The slots reserved for MusicBrainz went beyond
  the new limit from one test to the next. The test bench now resets them, and has a clock
  that can be moved forward.
- **MusicBrainz must be asked by one process at a time**, as its limit of one request per
  second cannot be shared between processes.

## 7. Explored, not started

- **Sending playlists to ListenBrainz.** Its
  [API](https://listenbrainz.readthedocs.io/en/latest/users/api/playlist.html) can create a
  playlist (`POST /1/playlist/create`) and export it to another service
  (`POST /1/playlist/{playlist_mbid}/export/{service}`). Both need a token, and each track
  needs a MusicBrainz recording ID. The documentation does not list the services. None of
  this was tried.

## Reproducing the measures

The scripts and the data were temporary, and are not in the repository. The behaviours are
covered by the tests:

```bash
.venv/bin/python -m pytest          # offline
.venv/bin/python -m pytest -m live  # real APIs, about one minute
```
