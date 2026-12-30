# /// script
# requires-python = ">=3.12"
# dependencies = ["av==19.1.0", "mcp==2.4.1", "yt-dlp[default]==2026.12.12"]
# ///
"""MCP server that gives an agent the transcript of a YouTube video."""

import json
from typing import Annotated

import av
import yt_dlp
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from speech import hear
from transcript import (
    Track,
    TranscriptError,
    Video,
    choose_track,
    parse_captions,
    render,
    video_id,
)

server = MCPServer(
    "youtube",
    instructions=(
        "Use get_youtube_transcript whenever the user gives a YouTube link or asks about a "
        "YouTube video. The code sandbox and web search cannot open YouTube."
    ),
)


class SilentLogger:
    """Keeps yt-dlp off stdout, which carries the MCP protocol."""

    def debug(self, message: str) -> None: ...
    def warning(self, message: str) -> None: ...
    def error(self, message: str) -> None: ...


YDL_OPTIONS = {
    "skip_download": True,
    "ignore_no_formats_error": True,
    "cachedir": False,
    "socket_timeout": 15,
    "retries": 2,
    "extractor_retries": 1,
    "logger": SilentLogger(),
}


HEARD = (
    "none on YouTube, so this server transcribed the sound. It mishears names and numbers more "
    "often than captions do, and marks speech it could not recognize"
)


def details(video: str, **options) -> dict:
    with yt_dlp.YoutubeDL(YDL_OPTIONS | options) as ydl:
        return ydl.extract_info(
            f"https://www.youtube.com/watch?v={video}", download=False, process=False
        )


def fetch(video: str, language: str | None) -> Video:
    info = details(video)
    if not info.get("formats") and not info.get("automatic_captions") and not info.get("subtitles"):
        # The lenient option hides why a video is unavailable. The strict one raises the reason.
        details(video, ignore_no_formats_error=False)
    with yt_dlp.YoutubeDL(YDL_OPTIONS) as ydl:
        track = choose_track(info, language)
        if not track:
            job = hear(info, YDL_OPTIONS)
            complete = job.done  # Read before the lines, which can still grow.
            spoken = Track(job.language, HEARD, "")
            return Video.from_info(info, spoken, tuple(job.lines), complete)
        with ydl.urlopen(track.url) as response:
            captions = parse_captions(json.load(response))
    return Video.from_info(info, track, captions)


def explain(error: Exception) -> str:
    reason = str(error).removeprefix("ERROR: ")
    if "429" in reason:
        return "YouTube is rate limiting this server. Wait a few minutes, then try again."
    return (
        f"YouTube did not return this video. Its reason: {reason.rstrip('.')}. "
        "If every video fails, the plugin's yt-dlp version is out of date and the "
        "administrator should run update.sh."
    )


@server.tool(structured_output=False)
def get_youtube_transcript(
    url: Annotated[str, Field(description="YouTube link or 11-character video ID")],
    language: Annotated[
        str | None,
        Field(
            description="Caption language code such as 'en'. Omit it to get the language "
            "spoken in the video, which is the most accurate, and translate it yourself."
        ),
    ] = None,
    start_seconds: Annotated[
        int,
        Field(ge=0, description="Where to start. Use the value given at the end of a partial transcript."),
    ] = 0,
) -> str:
    """Get the full transcript of a YouTube video with timestamps, plus its title, channel,
    date, chapters and description. Use it to summarize a video, extract key points, answer
    questions about it, or make notes, a cheat sheet or slides from it. A video without captions
    is transcribed from its sound, which can take several calls."""
    try:
        return render(fetch(video_id(url), language), start_seconds)
    except TranscriptError as error:
        raise ToolError(str(error)) from error
    except (yt_dlp.utils.YoutubeDLError, yt_dlp.networking.exceptions.RequestError) as error:
        raise ToolError(explain(error)) from error
    except (OSError, RuntimeError, av.FFmpegError) as error:
        raise ToolError(f"This video has no captions, and transcribing its sound failed: {error}") from error


if __name__ == "__main__":
    server.run()
