# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp==2.4.1"]
# ///
"""Starts the plugin the way LibreChat does and reads real videos.

Usage: uv run --script live_check.py PLUGIN_DIR DATA_DIR VIDEO...
VIDEO is LINK, LINK,LANGUAGE or LINK,LANGUAGE,START. Exits with the number of videos that failed.
"""

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(plugin: str, data: str, *videos: str) -> int:
    entry = json.loads(Path(plugin, "mcp.json").read_text())["mcpServers"]["youtube"]
    fill = lambda text: text.replace("${PLUGIN_ROOT}", plugin).replace("${PLUGIN_DATA}", data)
    parameters = StdioServerParameters(
        command=entry["command"],
        args=[fill(argument) for argument in entry["args"]],
        env={"PATH": os.environ["PATH"], "HOME": "/", "PLUGIN_DATA": data, **{k: fill(v) for k, v in entry["env"].items()}},
        cwd=plugin,
    )
    failures = 0
    began = time.time()
    async with stdio_client(parameters) as streams, ClientSession(*streams) as session:
        await session.initialize()
        names = [tool.name for tool in (await session.list_tools()).tools]
        print(f"started in {time.time() - began:.1f}s, tools: {names}")

        async def read(video: str) -> None:
            nonlocal failures
            link, language, start = (video.split(",") + ["", ""])[:3]
            arguments = {"url": link}
            if language:
                arguments["language"] = language
            if start:
                arguments["start_seconds"] = int(start)
            began = time.time()
            calls, slowest, pages = 0, 0.0, []
            while True:
                called = time.time()
                result = await session.call_tool("get_youtube_transcript", arguments)
                calls, slowest = calls + 1, max(slowest, time.time() - called)
                pages.append(result.content[0].text)
                following = re.search(r"start_seconds=(\d+)", pages[-1])
                if not following or start:
                    break
                arguments["start_seconds"] = int(following[1])
            text = "\n".join(pages)
            failed = bool(getattr(result, "is_error", getattr(result, "isError", False)))
            failures += failed
            shown = [l for l in text.splitlines() if l.startswith(("Title", "Length", "Captions", "["))][:4]
            print(f"\n{video} error={failed} chars={len(text)} {time.time() - began:.1f}s "
                  f"calls={calls} slowest={slowest:.1f}s")
            print("  " + "\n  ".join(shown or [text[:300]]))
            print("  ... " + text[-110:].replace("\n", " "))

        await asyncio.gather(*(read(video) for video in videos))
    return failures


sys.exit(asyncio.run(main(*sys.argv[1:])))
