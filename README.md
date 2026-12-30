# YouTube plugin for LibreChat

Give an agent a YouTube link and it can read what the video says. It can then write a summary, key points, a cheat sheet or slides.

The code sandbox has no internet, and web search cannot open a video. This plugin runs in the LibreChat container, which does have internet. It fetches the captions and hands them to the agent as text. If a video has no captions, it transcribes the sound on the CPU with [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR). It needs no API key and no GPU.

## Use it

Paste a link into a chat that has the tool and say what you want:

- "Extract the key data from this video and make a cheat sheet: LINK"
- "Make a PowerPoint for my team from LINK"
- "Lag et sammendrag på norsk: LINK"

To give another saved agent the tool, open it in the Agent Builder, add the MCP server `youtube`, and save.

## Limits

- It reads what is said. It does not see the picture.
- Some videos have no captions, and then it transcribes the sound. This is automatic and there is no switch. Nothing runs between videos. In two searches for Norwegian business and economics videos on 30 December 2026, 11 of 24 had none. In one Italian and one English search it was 1 of 12 and 0 of 12.
- Automatic captions mishear names and numbers. The transcribed sound does so more often, mostly with dialects and poor sound. Speech it could not recognize is marked in the text.
- YouTube refuses some sound downloads at random (6 of 24 links on 30 December 2026). The plugin asks for a new link up to 6 times.
- LibreChat stops waiting for a tool after 60 seconds. A long video without captions therefore arrives in parts, over several calls. The limit is 4 hours.
- The first video in a new language group downloads a speech model of 30 to 40 MB into the plugin's data folder.
- Private, members-only and age-restricted videos do not work.

## Install

You need LibreChat in Docker Compose on an x86-64 machine, in a version that supports agent plugins. It was built and tested on v0.9.0-rc1.

With the script:

```bash
python3 install.py path/to/LibreChat           # shows the changes
python3 install.py path/to/LibreChat --apply   # makes them, with backups
cd path/to/LibreChat && docker compose up -d --no-deps api
```

The script expects a `docker-compose.override.yml` that mounts `./librechat.yaml:/app/librechat.yaml`, and at least one entry under `modelSpecs.list` in `librechat.yaml` with `deferLoading: true`. If your setup differs, do it by hand:

1. Copy `plugin/youtube` to `path/to/LibreChat/plugin/youtube`.
2. Add `- ./plugin:/app/plugin:ro` to the volumes of the `api` service in `docker-compose.override.yml`.
3. Add `mcpServers: ['youtube']` to each entry under `modelSpecs.list` that should have the tool. For saved agents, use the Agent Builder instead.
4. Run `docker compose up -d --no-deps api`.

`enable_agents.js` adds the tool to many saved agents at once, by name. Its first lines show the command.

## When every video fails

YouTube changed something and yt-dlp needs an update. Run `./update.sh`. It tries the newest version on real videos and restores the old one if they fail. Then run the two commands it prints.

## When chats say "configured to use MCP tools, but none are available"

The tool did not start, and chats that include it stop too. The first start downloads its packages from PyPI, so it needs internet once. Look at `docker logs LibreChat | grep youtube`, then run `docker restart LibreChat`. If that does not help, follow "Remove".

## Remove

1. Take the tool out of the saved agents first. An agent whose only MCP server is missing fails on every message.

   ```bash
   docker exec -i chat-mongodb mongosh --quiet LibreChat < disable_agents.js
   ```
2. Delete the `./plugin:/app/plugin:ro` line from `path/to/LibreChat/docker-compose.override.yml`.
3. Delete the `mcpServers: ['youtube']` lines from `path/to/LibreChat/librechat.yaml`.
4. Run `cd path/to/LibreChat && docker compose up -d --no-deps api`.

## Files

| Path | What it is |
|---|---|
| `plugin/youtube/mcp.json` | Tells LibreChat how to start the tool |
| `plugin/youtube/server/server.py` | The tool `get_youtube_transcript` |
| `plugin/youtube/server/transcript.py` | Link checks, caption choice and text layout |
| `plugin/youtube/server/speech.py` | Transcribes videos without captions, in the background |
| `plugin/youtube/server/models.json` | Which speech model reads which language, with checksums |
| `plugin/youtube/bin/listen` | The recognizer program, built from `recognizer/` by `recognizer/build.sh` |
| `plugin/youtube/skills/youtube-video/SKILL.md` | How agents turn a transcript into notes or slides |
| `tests/test_transcript.py` | Offline tests: `uv run --no-project --with pytest pytest tests` |
| `tests/in_image.sh` | Reads real videos inside the LibreChat image: `tests/in_image.sh LINK` |

## Licence

The code is under the [MIT License](LICENSE). The program `plugin/youtube/bin/listen` also contains [TinyASR](https://github.com/dkaraush/tinyasr) (Apache 2.0), the Rust standard library (MIT or Apache 2.0) and musl (MIT). Their licences are in `licenses/`. The speech models are not in this repository. The plugin downloads them from Hugging Face, where they are under Apache 2.0.

This project is not connected to YouTube or LibreChat. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) to read captions and download sound. Check that YouTube's terms and the law where you live allow your use.
