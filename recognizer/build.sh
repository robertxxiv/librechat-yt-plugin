#!/bin/sh
# Builds plugin/youtube/bin/listen, one static program that runs on any x86-64 Linux.
# Argument: a tinyasr checkout. Without one it downloads the pinned revision (about 1.3 GB, mostly models).
set -eu
cd "$(dirname "$0")/.."
revision=c2e03f26442ab2e4b9e14c3919a85eede2f86d84
source=${1:-$(mktemp -d)}
if [ $# -eq 0 ]; then
  git -C "$source" init -q
  git -C "$source" fetch -q --depth 1 https://github.com/dkaraush/tinyasr "$revision"
  git -C "$source" checkout -q FETCH_HEAD
fi
[ "$(git -C "$source" rev-parse HEAD)" = "$revision" ] || { echo "Wrong tinyasr revision" >&2; exit 1; }
built=$(mktemp)
docker run --rm --network none --user "$(id -u):$(id -g)" -e CARGO_HOME=/tmp/cargo \
  -v "$(cd "$source" && pwd):/tinyasr:ro" -v "$PWD/recognizer:/listen:ro" rust:1-alpine sh -ec '
    mkdir /tmp/tinyasr; cp -r /tinyasr/src /tinyasr/Cargo.toml /tinyasr/README.md /tmp/tinyasr/
    cp -r /listen /tmp/listen; cd /tmp/listen
    cargo build --release --offline >&2; cat target/release/listen' > "$built"
chmod 755 "$built"
mv "$built" plugin/youtube/bin/listen
