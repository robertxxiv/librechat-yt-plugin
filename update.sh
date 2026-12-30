#!/bin/sh
# Moves yt-dlp to its newest release, tests it on real videos, and keeps it only if they all work.
# Run it when every video starts to fail, because YouTube changes and yt-dlp follows.
set -eu
cd "$(dirname "$0")"
server=plugin/youtube/server/server.py
saved=$(mktemp -d)
cp "$server" "$server.lock" "$saved/"
restore() { cp "$saved/server.py" "$server"; cp "$saved/server.py.lock" "$server.lock"; echo "The new version failed. Nothing was changed."; }

latest=$(curl -fsS https://pypi.org/pypi/yt-dlp/json | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])')
echo "Trying yt-dlp $latest"
trap restore EXIT
sed -i -E "s/yt-dlp\[default\]==[0-9.]+/yt-dlp[default]==$latest/" "$server"
uv lock --quiet --script "$server"
tests/in_image.sh jNQXAC9IVRw dQw4w9WgXcQ g-hcXrGMkLo duak9PkQ3oo
trap - EXIT
echo "Works. Now run: python3 install.py path/to/LibreChat --apply && docker restart LibreChat"
