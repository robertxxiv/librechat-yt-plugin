"""Transcribes a video from its sound, for videos that have no captions. Runs on the CPU.

LibreChat stops waiting for a tool after 60 seconds, so the work runs in the background and each
call returns what is ready. The finished text stays in memory for the pages that follow.
"""

import gzip
import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import av
import yt_dlp

from transcript import Line, TranscriptError, base

CALL_SECONDS = 45
LONGEST_VIDEO = 4 * 3600
RATE = 16_000
THREADS = "4"
REMEMBERED_VIDEOS = 20
DOWNLOAD_TRIES = 6

LISTEN = Path(__file__).parent.parent / "bin" / "listen"
MODELS = json.loads(Path(__file__).with_name("models.json").read_text())
SOURCE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve"


@dataclass
class Job:
    language: str = ""
    lines: list[Line] = field(default_factory=list)
    done: bool = False
    error: Exception | None = None
    finished: threading.Event = field(default_factory=threading.Event)


jobs: dict[str, Job] = {}
jobs_lock = threading.Lock()
one_at_a_time = threading.Lock()


def model(name: str) -> Path:
    """Returns a model file, downloading it the first time it is needed."""
    target = Path(os.environ["PLUGIN_DATA"], "models", name)
    if target.exists():
        return target
    archive = f"{name}.gz"
    with urllib.request.urlopen(f"{SOURCE}/{MODELS['revision']}/models/{archive}", timeout=30) as response:
        packed = response.read()
    if hashlib.sha256(packed).hexdigest() != MODELS["sha256"][archive]:
        raise TranscriptError(f"The speech model {name} arrived damaged. Try again later.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as part:
        part.write(gzip.decompress(packed))
    os.replace(part.name, target)
    return target


def samples(audio: Path) -> Iterator[bytes]:
    """Decodes a file to 16 kHz mono float samples."""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
    with av.open(str(audio)) as container:
        for frame in container.decode(audio=0):
            for piece in resampler.resample(frame):
                yield bytes(piece.planes[0])[: piece.samples * 4]


def listen(audio: Iterator[bytes], *arguments: str | Path) -> Iterator[str]:
    """Runs the recognizer on the samples and yields the lines it prints."""
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            ["nice", "-n", "19", LISTEN, *arguments],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
        )
        broken: list[Exception] = []

        def feed() -> None:
            try:
                with process.stdin as pipe:
                    for piece in audio:
                        pipe.write(piece)
            except BrokenPipeError:
                pass  # The recognizer stopped. Its exit code says why.
            except Exception as error:
                broken.append(error)

        feeder = threading.Thread(target=feed, daemon=True)
        feeder.start()
        try:
            for line in process.stdout:
                yield line.decode().strip()
            feeder.join()
        finally:
            if feeder.is_alive():
                process.kill()
            code = process.wait()
        if broken:
            raise broken[0]
        if code:
            errors.seek(0)
            raise RuntimeError(errors.read().decode(errors="replace").strip() or f"exit code {code}")


def parse(line: str) -> Line:
    said = json.loads(line)
    if "missed" in said:
        return Line(said["start"], f"[About {said['missed']:.0f} seconds of speech here could not be recognized.]")
    return Line(said["start"], said["text"])


def download(video: str, folder: str, options: dict) -> Path:
    """Downloads the sound. YouTube refuses some of the links it hands out, so a refusal gets a new link."""
    audio = {
        "skip_download": False,
        "ignore_no_formats_error": False,
        "format": "ba[abr<=80]/ba/b",
        "noprogress": True,
        "js_runtimes": {"node": {}},
    }
    for attempt in range(DOWNLOAD_TRIES):
        time.sleep(2 * attempt)
        target = Path(folder, str(attempt))
        try:
            with yt_dlp.YoutubeDL(options | audio | {"outtmpl": f"{target}/audio.%(ext)s"}) as ydl:
                ydl.extract_info(f"https://www.youtube.com/watch?v={video}")
            return next(target.glob("audio.*"))
        except yt_dlp.utils.DownloadError as error:
            if "HTTP Error 403" not in str(error):
                raise
    raise TranscriptError(
        "This video has no captions, and YouTube refused to hand over its sound. "
        "This often passes. Try again in a few minutes."
    )


def transcribe(video: str, options: dict, job: Job) -> None:
    with tempfile.TemporaryDirectory() as folder:
        audio = download(video, folder, options)
        voice, detector = model("silero_vad.onnx"), model("tinylid.bin")
        try:
            job.language = next(listen(samples(audio), "detect", voice, detector))
        except RuntimeError as error:
            if str(error) != "no speech":
                raise
            raise TranscriptError(
                "This video has no captions, and no speech was found in it. "
                "Tell the user. Do not guess what the video says."
            ) from error
        pack = MODELS["languages"].get(base(job.language))
        if not pack:
            raise TranscriptError(
                f"This video has no captions, and its language ({job.language}) cannot be transcribed. "
                "Tell the user. Do not guess what the video says."
            )
        recognizer = [voice, detector, model(f"{pack}.tzf"), model("tinypar.tpar"), job.language, THREADS]
        for line in listen(samples(audio), "transcribe", *recognizer):
            job.lines.append(parse(line))
    if not job.lines:
        raise TranscriptError("This video has no captions, and no speech was found in it. Tell the user.")


def run(video: str, options: dict, job: Job) -> None:
    try:
        with one_at_a_time:
            transcribe(video, options, job)
        job.done = True
    except Exception as error:
        job.error = error
        with jobs_lock:
            jobs.pop(video, None)  # The next call starts over.
    finally:
        job.finished.set()


def hear(info: dict, options: dict, called: float) -> Job:
    """Starts or joins the transcription of a video and waits until it is done or time is up.

    `called` is when the tool call began, on the monotonic clock."""
    if info.get("live_status") in {"is_live", "is_upcoming"}:
        raise TranscriptError("This is a live stream without captions. It can be read after it ends.")
    if (info.get("duration") or 0) > LONGEST_VIDEO:
        raise TranscriptError("This video has no captions and is longer than 4 hours, too long to transcribe.")
    video = info["id"]
    with jobs_lock:
        job = jobs.get(video)
        if not job:
            job = jobs[video] = Job()
            for old in [key for key, kept in jobs.items() if kept.done][: max(0, len(jobs) - REMEMBERED_VIDEOS)]:
                del jobs[old]
            threading.Thread(target=run, args=(video, options, job), daemon=True).start()
    job.finished.wait(max(0, called + CALL_SECONDS - time.monotonic()))
    if isinstance(job.error, (TranscriptError, yt_dlp.utils.YoutubeDLError)):
        raise job.error
    if job.error:
        raise TranscriptError(f"This video has no captions, and transcribing its sound failed: {job.error}")
    return job
