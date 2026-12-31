"""AcousticBrainz audio features for MCP.

AcousticBrainz (Music Technology Group, UPF) analyzes audio with Essentia and serves
the features per MusicBrainz recording MBID: danceability, mood and genre classifiers,
key, BPM, timbre, loudness... Read access needs no key. The limit is one query per
second, enforced here for the whole process; up to 25 recordings can be asked in one
query, which is what `get_features` does.

The features of a recording never change, so they are cached forever, one entry per
recording: the same batch is hardly ever requested twice, but the same recordings are.

API docs: https://acousticbrainz.readthedocs.io/api.html
"""

import asyncio
from collections.abc import Callable, Iterable
from itertools import batched
from typing import Any

from pydantic import BaseModel, ConfigDict

from .cache import FOREVER, cached_items, fetch_each
from .errors import UpstreamUnavailableError
from .http import ApiClient
from .musicbrainz import check_mbid

ACOUSTICBRAINZ_API_BASE = "https://acousticbrainz.org/api/v1"

# Recordings per batch query, and total accepted by get_features.
MAX_PER_QUERY = 25
MAX_FEATURES = 100

# Lifetime of "no data for this recording". New ones are hardly expected, as
# AcousticBrainz stopped collecting data in 2022.
MISSING_TTL = 30 * 86400

# One query per second, as the API asks (measured over a 10 s window).
_api = ApiClient(
    "acousticbrainz", "AcousticBrainz", ACOUSTICBRAINZ_API_BASE, min_interval=1.1
)

# Tags of the analyzed file worth keeping; the rest is file noise.
_TAG_FIELDS = (
    "artist",
    "title",
    "album",
    "date",
    "genre",
    "tracknumber",
    "musicbrainz_recordingid",
    "musicbrainz_artistid",
    "musicbrainz_albumartistid",
    "musicbrainz_albumid",
)
_AUDIO_FIELDS = ("length", "codec", "lossless", "bit_rate", "analysis_sample_rate")

# Low-level sections kept whole; the other ones are reduced to their mean.
_RHYTHM_FIELDS = (
    "bpm",
    "beats_count",
    "onset_rate",
    "danceability",
    "bpm_histogram_first_peak_bpm",
    "bpm_histogram_first_peak_weight",
    "bpm_histogram_second_peak_bpm",
    "bpm_histogram_second_peak_weight",
)
_TONAL_FIELDS = (
    "key_key",
    "key_scale",
    "key_strength",
    "chords_key",
    "chords_scale",
    "chords_changes_rate",
    "chords_number_rate",
    "tuning_frequency",
    "tuning_equal_tempered_deviation",
    "tuning_diatonic_strength",
    "tuning_nontempered_energy_ratio",
    "hpcp_entropy",
)


class Prediction(BaseModel):
    """One classifier output: the chosen class, its probability, the distribution."""

    model_config = ConfigDict(populate_by_name=True)

    value: str | None = None
    probability: float | None = None
    all: dict[str, float] | None = None


class AcousticBrainzHighLevel(BaseModel):
    """High-level classifiers of one recording, plus the tags of the analyzed file."""

    model_config = ConfigDict(populate_by_name=True)

    mbid: str
    artist: str | None = None
    title: str | None = None
    album: str | None = None
    date: str | None = None
    length: float | None = None  # seconds
    codec: str | None = None
    lossless: bool | None = None
    # danceability, gender, timbre, voice_instrumental, tonal_atonal, ismir04_rhythm,
    # genre_dortmund, genre_electronic, genre_rosamerica, genre_tzanetakis,
    # mood_acoustic, mood_aggressive, ..., moods_mirex
    predictions: dict[str, Prediction] = {}


class AcousticBrainzLowLevel(BaseModel):
    """Low-level descriptors of one recording: rhythm, tonal, and scalar features."""

    model_config = ConfigDict(populate_by_name=True)

    mbid: str
    rhythm: dict[str, Any] = {}  # bpm, beats_count, onset_rate, danceability...
    tonal: dict[str, Any] = {}  # key_key, key_scale, key_strength, chords_...
    lowlevel: dict[str, float] = {}  # scalar descriptors, means of the others


class AcousticBrainzFeatures(BaseModel):
    """Compact mix of both levels, e.g. to pick the tracks of a playlist by mood."""

    model_config = ConfigDict(populate_by_name=True)

    mbid: str
    length: float | None = None  # seconds
    bpm: float | None = None
    key: str | None = None  # e.g. "G major"
    key_strength: float | None = None
    danceability: Prediction | None = None
    voice_instrumental: Prediction | None = None
    timbre: Prediction | None = None
    ismir04_rhythm: Prediction | None = None  # dance style: Tango, ChaChaCha...
    genres: dict[
        str, Prediction
    ] = {}  # one entry per taxonomy: tzanetakis, electronic...
    moods: dict[str, Prediction] = {}  # acoustic, aggressive, electronic, happy...
    average_loudness: float | None = None
    dissonance: float | None = None
    dynamic_complexity: float | None = None


def _trim_prediction(data: Any) -> Any:
    """Drop the model versions, the same for every recording."""
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k != "version"}
    return data


def _trim_metadata(metadata: dict) -> dict:
    tags = metadata.get("tags") or {}
    audio = metadata.get("audio_properties") or {}
    return {
        "tags": {k: v for k, v in tags.items() if k in _TAG_FIELDS},
        "audio": {k: v for k, v in audio.items() if k in _AUDIO_FIELDS},
    }


def _trim_high(doc: dict, mbid: str) -> dict:
    return {
        "mbid": mbid,
        **_trim_metadata(doc.get("metadata") or {}),
        "highlevel": {
            k: _trim_prediction(v) for k, v in (doc.get("highlevel") or {}).items()
        },
    }


def _trim_low(doc: dict, mbid: str) -> dict:
    rhythm = doc.get("rhythm") or {}
    tonal = doc.get("tonal") or {}
    lowlevel: dict[str, float] = {}
    for key, value in (doc.get("lowlevel") or {}).items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            lowlevel[key] = value
        elif isinstance(value, dict) and isinstance(value.get("mean"), (int, float)):
            lowlevel[key] = value["mean"]
    return {
        "mbid": mbid,
        "rhythm": {k: rhythm[k] for k in _RHYTHM_FIELDS if k in rhythm},
        "tonal": {
            k: (v if not isinstance(v := tonal[k], dict) else v.get("mean"))
            for k in _TONAL_FIELDS
            if k in tonal
        },
        "lowlevel": lowlevel,
    }


def _from_batch(data: Any, mbid: str, trim: Callable[[dict, str], dict]) -> dict | None:
    """Trimmed document of a recording, from the {mbid: {"0": doc}} batch response."""
    entry = (data or {}).get(mbid)
    doc = next(iter(entry.values()), None) if isinstance(entry, dict) else None
    return trim(doc, mbid) if isinstance(doc, dict) else None


def _first(values: Any) -> Any:
    return values[0] if isinstance(values, list) and values else values


def _prediction(data: Any) -> Prediction:
    if not isinstance(data, dict):
        return Prediction()
    all = data.get("all")
    return Prediction(
        value=data.get("value"),
        probability=data.get("probability"),
        all=all if isinstance(all, dict) else None,
    )


def _parse_high(trimmed: dict) -> AcousticBrainzHighLevel:
    tags = {k: _first(v) for k, v in trimmed.get("tags", {}).items()}
    audio = trimmed.get("audio", {})
    lossless = audio.get("lossless")
    return AcousticBrainzHighLevel(
        mbid=trimmed["mbid"],
        artist=tags.get("artist"),
        title=tags.get("title"),
        album=tags.get("album"),
        date=tags.get("date"),
        length=audio.get("length"),
        codec=audio.get("codec"),
        lossless=bool(lossless) if lossless is not None else None,
        predictions={
            k: _prediction(v) for k, v in trimmed.get("highlevel", {}).items()
        },
    )


def _parse_low(trimmed: dict) -> AcousticBrainzLowLevel:
    return AcousticBrainzLowLevel(
        mbid=trimmed["mbid"],
        rhythm=trimmed.get("rhythm", {}),
        tonal=trimmed.get("tonal", {}),
        lowlevel=trimmed.get("lowlevel", {}),
    )


def _parse_features(mbid: str, high: dict, low: dict) -> AcousticBrainzFeatures:
    predictions = {k: _prediction(v) for k, v in high.get("highlevel", {}).items()}
    tonal = low.get("tonal", {})
    key = None
    if tonal.get("key_key"):
        key = f"{tonal['key_key']} {tonal.get('key_scale') or ''}".strip()
    lowlevel = low.get("lowlevel", {})
    return AcousticBrainzFeatures(
        mbid=mbid,
        length=high.get("audio", {}).get("length"),
        bpm=low.get("rhythm", {}).get("bpm"),
        key=key,
        key_strength=tonal.get("key_strength"),
        danceability=predictions.get("danceability"),
        voice_instrumental=predictions.get("voice_instrumental"),
        timbre=predictions.get("timbre"),
        ismir04_rhythm=predictions.get("ismir04_rhythm"),
        genres={
            k.removeprefix("genre_"): v
            for k, v in predictions.items()
            if k.startswith("genre_")
        },
        moods={
            k.removeprefix("mood_"): v
            for k, v in predictions.items()
            if k.startswith("mood_") or k == "moods_mirex"
        },
        average_loudness=lowlevel.get("average_loudness"),
        dissonance=lowlevel.get("dissonance"),
        dynamic_complexity=lowlevel.get("dynamic_complexity"),
    )


async def get_high_level(mbid: str) -> AcousticBrainzHighLevel:
    """High-level features of one recording, or NotFoundError when unknown to AcousticBrainz."""
    mbid = check_mbid(mbid)
    data = await _api.get(
        f"/{mbid}/high-level",
        transform=lambda doc: _trim_high(doc, mbid),
        not_found=f"No AcousticBrainz data for recording {mbid}",
    )
    return _parse_high(data)


async def get_low_level(mbid: str) -> AcousticBrainzLowLevel:
    """Low-level features of one recording, or NotFoundError when unknown."""
    mbid = check_mbid(mbid)
    data = await _api.get(
        f"/{mbid}/low-level",
        transform=lambda doc: _trim_low(doc, mbid),
        not_found=f"No AcousticBrainz data for recording {mbid}",
    )
    return _parse_low(data)


async def _documents(
    level: str, mbids: list[str], trim: Callable[[dict, str], dict]
) -> dict[str, dict | None]:
    """Trimmed document of each recording, or None when AcousticBrainz has no data.

    The recordings of a query that fails are left out.
    """

    async def fetch_batch(batch: tuple[str, ...]) -> dict[str, dict | None]:
        # The IDs are in a single parameter: when it is repeated, only the first counts.
        data = await _api.get(
            f"/{level}", {"recording_ids": ";".join(batch)}, cache=False
        )
        return {mbid: _from_batch(data, mbid, trim) for mbid in batch}

    async def fetch(unknown: list[str]) -> dict[str, dict | None]:
        answers = await fetch_each(batched(unknown, MAX_PER_QUERY), fetch_batch)
        return {mbid: doc for docs in answers.values() for mbid, doc in docs.items()}

    documents, _ = await cached_items(
        "acousticbrainz",
        f"/{level}",
        mbids,
        fetch,
        ttl=lambda doc: FOREVER if doc else MISSING_TTL,
    )
    return documents


async def get_features(mbids: Iterable[str]) -> dict:
    """Compact features for several recordings, in batches of 25 per query.

    Recordings without AcousticBrainz data are listed in `missing`, and those of a query
    that failed in `unanswered`.
    """
    wanted = list(dict.fromkeys(check_mbid(m) for m in mbids))[:MAX_FEATURES]
    highs, lows = await asyncio.gather(
        _documents("high-level", wanted, _trim_high),
        _documents("low-level", wanted, _trim_low),
    )
    features, missing, unanswered = [], [], []
    for mbid in wanted:
        high, low = highs.get(mbid), lows.get(mbid)
        if high and low:
            features.append(_parse_features(mbid, high, low))
        elif mbid in highs and mbid in lows:
            missing.append(mbid)
        else:
            unanswered.append(mbid)
    if unanswered and len(unanswered) == len(wanted):
        raise UpstreamUnavailableError("AcousticBrainz is unavailable")
    result = {"features": features, "missing": missing}
    return result | {"unanswered": unanswered} if unanswered else result
