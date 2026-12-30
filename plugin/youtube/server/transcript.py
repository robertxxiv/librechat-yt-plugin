"""Turns yt-dlp's video details and YouTube's caption JSON into text for a model."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

PAGE_CHARS = 80_000
PARAGRAPH_SECONDS = 30
DESCRIPTION_CHARS = 2_000
ORIGINAL_AUDIO_PREFERENCE = 10

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtube-nocookie.com", "www.youtube-nocookie.com"}


class TranscriptError(Exception):
    """A problem the user can understand and act on."""


@dataclass(frozen=True)
class Track:
    language: str
    kind: str
    url: str


@dataclass(frozen=True)
class Line:
    start: float
    text: str


@dataclass(frozen=True)
class Video:
    id: str
    title: str
    channel: str
    published: str
    duration: int
    description: str
    chapters: tuple[Line, ...]
    track: Track
    captions: tuple[Line, ...]
    complete: bool

    @classmethod
    def from_info(
        cls, info: dict, track: Track, captions: tuple[Line, ...], complete: bool = True
    ) -> "Video":
        date = info.get("upload_date") or ""
        return cls(
            id=info["id"],
            title=info.get("title") or "Untitled",
            channel=info.get("channel") or info.get("uploader") or "Unknown",
            published=f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else "Unknown",
            duration=int(info.get("duration") or 0),
            description=(info.get("description") or "").strip(),
            chapters=tuple(
                Line(chapter.get("start_time") or 0, chapter.get("title") or "Untitled")
                for chapter in info.get("chapters") or []
            ),
            track=track,
            captions=captions,
            complete=complete,
        )


def video_id(url: str) -> str:
    text = url.strip()
    if VIDEO_ID.fullmatch(text):
        return text
    try:
        parsed = urlparse(text if "://" in text else f"https://{text}")
    except ValueError as error:
        raise TranscriptError(f"'{url}' is not a valid link.") from error
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]
    candidate = ""
    if host == "youtu.be" and parts:
        candidate = parts[0]
    elif host in YOUTUBE_HOSTS:
        if parts[:1] == ["watch"]:
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        elif len(parts) > 1 and parts[0] in {"shorts", "live", "embed", "v"}:
            candidate = parts[1]
    if VIDEO_ID.fullmatch(candidate):
        return candidate
    raise TranscriptError(
        f"'{url}' is not a link to one YouTube video. Channel, playlist and search links do not work."
    )


def base(language: str) -> str:
    return language.lower().split("-")[0]


def original_language(info: dict) -> str | None:
    for audio in info.get("formats") or []:
        if audio.get("language_preference") == ORIGINAL_AUDIO_PREFERENCE and audio.get("language"):
            return audio["language"]
    return info.get("language")


def tracks(captions: dict | None, kind: str) -> list[Track]:
    return [
        Track(language, kind, option["url"])
        for language, options in (captions or {}).items()
        for option in options
        if option.get("ext") == "json3"
    ]


def choose_track(info: dict, requested: str | None) -> Track | None:
    """Prefers captions people wrote, then speech recognition, then YouTube's translation.

    Returns None for a video without captions."""
    written = tracks(info.get("subtitles"), "written by the uploader")
    automatic = tracks(info.get("automatic_captions"), "automatic, may mishear names and numbers")
    recognized = [
        Track(track.language.removesuffix("-orig"), track.kind, track.url)
        for track in automatic
        if track.language.endswith("-orig")
    ]
    translated = [
        Track(track.language, "translated by YouTube", track.url)
        for track in automatic
        if not track.language.endswith("-orig")
    ]
    if not written and not automatic:
        return None

    wanted = requested or original_language(info)
    if wanted:
        for group in (written, recognized, translated):
            matches = [track for track in group if base(track.language) == base(wanted)]
            if matches:
                return next((t for t in matches if t.language.lower() == wanted.lower()), matches[0])
    if requested:
        spoken = ", ".join(sorted({track.language for track in written + recognized}))
        raise TranscriptError(f"There are no '{requested}' captions. Available: {spoken}.")
    if len(recognized) == 1:
        spoken_language = base(recognized[0].language)
        return next((t for t in written if base(t.language) == spoken_language), recognized[0])
    return next((t for t in written if base(t.language) == "en"), (written + recognized + translated)[0])


def parse_captions(document: dict) -> tuple[Line, ...]:
    lines = []
    for event in document.get("events") or []:
        text = " ".join("".join(s.get("utf8", "") for s in event.get("segs") or []).split())
        if text:
            lines.append(Line(event.get("tStartMs", 0) / 1000, text))
    if not lines:
        raise TranscriptError("YouTube returned an empty transcript for this video. Try again later.")
    return tuple(lines)


def clock(seconds: float) -> str:
    minutes, second = divmod(int(seconds), 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour}:{minute:02}:{second:02}" if hour else f"{minute}:{second:02}"


def paragraphs(video: Video) -> list[Line]:
    """Joins caption lines into paragraphs of about 30 seconds that never cross a chapter."""
    starts = [chapter.start for chapter in video.chapters]
    result: list[Line] = []
    chapter = -1
    for line in video.captions:
        current = sum(start <= line.start for start in starts)
        if result and current == chapter and line.start - result[-1].start < PARAGRAPH_SECONDS:
            result[-1] = Line(result[-1].start, f"{result[-1].text} {line.text}")
        else:
            result.append(line)
        chapter = current
    return result


def header(video: Video) -> str:
    description = video.description
    if len(description) > DESCRIPTION_CHARS:
        description = description[:DESCRIPTION_CHARS] + " [shortened]"
    parts = [
        f"Title: {video.title}",
        f"Channel: {video.channel}",
        f"Published: {video.published}",
        f"Length: {clock(video.duration)}",
        f"Link: https://www.youtube.com/watch?v={video.id}",
        f"Link to a moment, here 1:30: https://www.youtube.com/watch?v={video.id}&t=90",
        f"Captions: {video.track.language}, {video.track.kind}",
    ]
    if video.chapters:
        parts += ["", "Chapters:"] + [f"[{clock(c.start)}] {c.text}" for c in video.chapters]
    if description:
        parts += ["", "Description:", description]
    return "\n".join(parts)


def render(video: Video, start_seconds: int = 0) -> str:
    remaining = [p for p in paragraphs(video) if int(p.start) >= start_seconds]
    # While the video is still being transcribed, the last paragraph can still grow.
    growing = None if video.complete else (remaining.pop() if remaining else Line(start_seconds, ""))
    if growing and not remaining:
        return (
            f"STILL TRANSCRIBING. This video has no captions, so its sound is being turned into text. "
            f"Call this tool again with start_seconds={start_seconds} to go on. Do not answer yet."
        )
    if not remaining:
        raise TranscriptError(f"The transcript ends before {clock(start_seconds)}.")

    body: list[str] = []
    size = 0
    following = int(growing.start) if growing else None
    for paragraph in remaining:
        text = f"[{clock(paragraph.start)}] {paragraph.text}"
        if body and size + len(text) > PAGE_CHARS:
            following = int(paragraph.start)
            break
        body.append(text)
        size += len(text)

    if following is None:
        ending = "End of transcript."
    else:
        ending = (
            f"PARTIAL TRANSCRIPT. It continues at {clock(following)}. "
            f"Call this tool again with start_seconds={following} before you answer."
        )
    top = [header(video)] if start_seconds == 0 else [f"Title: {video.title} (continued)"]
    return "\n\n".join([*top, "Transcript:", *body, ending])
