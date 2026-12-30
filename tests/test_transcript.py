import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "plugin/youtube/server"))

from transcript import (  # noqa: E402
    Line, Track, TranscriptError, Video, choose_track, parse_captions, render, video_id,
)

ID = "g-hcXrGMkLo"


@pytest.mark.parametrize("url", [
    ID, f"https://www.youtube.com/watch?v={ID}", f"https://youtu.be/{ID}?si=abc&t=10",
    f"youtube.com/watch?list=PL1&v={ID}", f"https://m.youtube.com/shorts/{ID}",
    f"https://www.youtube.com/live/{ID}?feature=share", f" https://www.youtube.com/embed/{ID} ",
])
def test_accepts_every_video_link_form(url):
    assert video_id(url) == ID


@pytest.mark.parametrize("url", [
    "", "https://evil.example/watch?v=" + ID, "https://youtube.com.evil.example/watch?v=" + ID,
    "https://www.youtube.com/@channel", "https://www.youtube.com/playlist?list=PL1",
    "http://127.0.0.1/" + ID, "http://[::1", "https://www.youtube.com/watch?v=short",
])
def test_rejects_anything_else(url):
    with pytest.raises(TranscriptError):
        video_id(url)


def captions(*languages):
    return {language: [{"ext": "vtt", "url": "x"}, {"ext": "json3", "url": language}] for language in languages}


def test_dubbed_video_uses_the_original_audio_language():
    info = {
        "formats": [{"language": "it", "language_preference": -1}, {"language": "en-US", "language_preference": 10}],
        "automatic_captions": captions("ab", "en", "it-orig", "en-orig"),
    }
    assert choose_track(info, None).url == "en-orig"


def test_written_captions_beat_automatic_ones():
    info = {"language": "en", "subtitles": captions("de", "en"), "automatic_captions": captions("en-orig")}
    assert choose_track(info, None).kind == "written by the uploader"


def test_unknown_language_uses_the_recognized_speech():
    info = {"subtitles": captions("en"), "automatic_captions": captions("en", "no-orig")}
    assert choose_track(info, None).url == "no-orig"


def test_requested_language_can_be_a_translation():
    info = {"language": "en", "automatic_captions": captions("en-orig", "it")}
    assert choose_track(info, "it").kind == "translated by YouTube"


@pytest.mark.parametrize("requested, written", [(None, "en-GB"), ("de", "de-DE")])
def test_written_captions_win_across_regional_codes(requested, written):
    info = {"language": "en", "subtitles": captions(written), "automatic_captions": captions("en-orig", "de")}
    assert choose_track(info, requested).url == written


def test_missing_language_lists_what_exists():
    with pytest.raises(TranscriptError, match="Available: de, en"):
        choose_track({"subtitles": captions("de", "en")}, "fr")


def test_live_chat_is_not_a_transcript():
    assert choose_track({"subtitles": {"live_chat": [{"ext": "json", "url": "x"}]}}, None) is None


def make_video(lines, chapters=(), complete=True):
    return Video(
        ID, "T", "C", "2026-12-29", 7200, "About", tuple(chapters), Track("en", "auto", "u"), tuple(lines), complete
    )


def test_paragraphs_break_at_chapters():
    text = render(make_video([Line(0, "a"), Line(5, "b"), Line(10, "c")], [Line(0, "One"), Line(10, "Two")]))
    assert "[0:00] a b\n\n[0:10] c" in text
    assert text.endswith("End of transcript.")


def test_reading_every_page_returns_every_line_once():
    lines = [Line(i * 31, f"line{i} " + "x" * 900) for i in range(200)]
    video, start, seen = make_video(lines), 0, []
    while True:
        page = render(video, start)
        seen += [word for word in page.split() if word.startswith("line")]
        if "start_seconds=" not in page:
            break
        start = int(page.split("start_seconds=")[1].split()[0])
    assert seen == [f"line{i}" for i in range(200)]


def test_reading_while_transcribing_returns_every_line_once():
    lines, start, seen = [Line(i * 7.3, f"line{i}") for i in range(200)], 0, []
    for ready in (0, 1, 3, 60, 60, 150, 200):
        page = render(make_video(lines[:ready], complete=ready == 200), start)
        seen += [word for word in page.split() if word.startswith("line")]
        if ready < 200:
            assert "End of transcript." not in page
            start = int(page.split("start_seconds=")[1].split()[0])
    assert seen == [f"line{i}" for i in range(200)]
    assert page.endswith("End of transcript.")


def test_captions_drop_layout_events():
    document = {"events": [
        {"tStartMs": 0}, {"tStartMs": 79, "segs": [{"utf8": "Here's"}, {"utf8": " how"}]},
        {"tStartMs": 90, "segs": [{"utf8": "\n"}]}, {"tStartMs": 1500, "segs": [{"utf8": "two\nrows"}]},
    ]}
    assert parse_captions(document) == (Line(0.079, "Here's how"), Line(1.5, "two rows"))


def test_link_to_a_moment_is_ready_to_copy():
    assert f"https://www.youtube.com/watch?v={ID}&t=90" in render(make_video([Line(0, "a")]))
