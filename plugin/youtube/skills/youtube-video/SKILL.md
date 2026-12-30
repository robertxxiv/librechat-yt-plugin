---
name: youtube-video
description: Turn a YouTube video into a summary, key points, notes, a cheat sheet, a quiz or slides. Use whenever the user shares a YouTube link and wants something made from the video.
---

# YouTube video

1. Call `get_youtube_transcript` with the link. If the tool is not loaded, find it with tool search first. The sandbox and web search cannot open YouTube.
2. If the result says PARTIAL TRANSCRIPT or STILL TRANSCRIBING, call the tool again with the `start_seconds` it gives until you reach "End of transcript." A long video without captions takes several calls.
3. If the tool returns an error, tell the user what it said. Never guess what a video says from its title.

## Writing from the transcript

- Use only what the transcript, chapters and description say. Mark anything you add yourself.
- Keep the numbers, names, steps, prices and dates. Those are the key data.
- Automatic captions mishear names and numbers. Compare them with the title and description, and mark the ones you cannot confirm.
- End each main point with a link to its moment, such as `[4:05](https://www.youtube.com/watch?v=VIDEO_ID&t=245)`. Always use this long form. A `youtu.be` link with `&t=` is broken.
- If the header says this server transcribed the sound, tell the user in one line that the video had no captions, so names and numbers need a check. If parts are marked as not recognized, say where they are, and do not fill them in.
- Leave out sponsor messages and requests to subscribe.
- You read the words only. If the speaker points at something on screen, say that you could not see it.
- Answer in the user's language, whatever language the video uses.

## Slides

Build a real .pptx file in the code sandbox, unless the user asks for another format. Write your content into the script, because the sandbox cannot read the transcript or the internet. Use a title slide, one idea per slide with at most five short bullets, and a last slide with the actions to take. Put the long link to its moment in each slide's notes.
