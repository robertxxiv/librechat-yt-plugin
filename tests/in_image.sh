#!/bin/sh
# Runs live_check.py in a throwaway copy of the LibreChat image. Arguments are videos.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
exec docker run --rm --user 1001:1001 -v "$root:/w:ro" --entrypoint sh \
  registry.librechat.ai/librechat-ai/librechat-dev:latest -c \
  'export UV_CACHE_DIR=/tmp/c; mkdir /tmp/d; exec uv run -q --script /w/tests/live_check.py /w/plugin/youtube /tmp/d "$@"' sh "$@"
