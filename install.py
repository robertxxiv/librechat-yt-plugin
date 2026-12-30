#!/usr/bin/env python3
"""Installs the YouTube plugin into a LibreChat folder. Prints the changes unless --apply is given.

It copies the plugin, mounts it in docker-compose.override.yml, and turns it on for every menu
entry in librechat.yaml that already defers its tools. Changed files get a backup next to them.
Running it again changes nothing. It does not restart LibreChat.
"""

import argparse
import difflib
import filecmp
import shutil
from datetime import datetime
from pathlib import Path

SOURCE = Path(__file__).parent / "plugin" / "youtube"
MOUNT = "      - ./plugin:/app/plugin:ro\n"
SPEC_ANCHOR = "      deferLoading: true\n"
SPEC_LINE = "      mcpServers: ['youtube']\n"


def with_mount(text: str) -> str:
    if MOUNT in text:
        return text
    anchor = "      - ./librechat.yaml:/app/librechat.yaml\n"
    if text.count(anchor) != 1:
        raise SystemExit(f"Add this under the api service's volumes by hand:\n{MOUNT}")
    return text.replace(anchor, anchor + MOUNT)


def with_specs(text: str) -> str:
    text = text.replace(SPEC_ANCHOR + SPEC_LINE, SPEC_ANCHOR)
    if SPEC_ANCHOR not in text:
        raise SystemExit("No menu entry has 'deferLoading: true'. Add mcpServers: ['youtube'] by hand.")
    return text.replace(SPEC_ANCHOR, SPEC_ANCHOR + SPEC_LINE)


def same_tree(left: Path, right: Path) -> bool:
    files = lambda root: sorted(
        p.relative_to(root) for p in root.rglob("*") if p.is_file() and p.parent.name != "__pycache__"
    )
    return right.is_dir() and files(left) == files(right) and all(
        filecmp.cmp(left / f, right / f, shallow=False) for f in files(left)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="the LibreChat folder")
    parser.add_argument("--apply", action="store_true")
    options = parser.parse_args()

    edits = {
        options.folder / "docker-compose.override.yml": with_mount,
        options.folder / "librechat.yaml": with_specs,
    }
    planned = {path: (path.read_text(), edit(path.read_text())) for path, edit in edits.items()}
    target = options.folder / "plugin" / "youtube"
    copy_needed = not same_tree(SOURCE, target)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")

    if copy_needed:
        print(f"copy {SOURCE} to {target}")
        if options.apply:
            if target.exists():
                backups = options.folder / "plugin-backups"
                backups.mkdir(exist_ok=True)
                target.rename(backups / f"youtube-{stamp}")
            shutil.copytree(SOURCE, target, ignore=shutil.ignore_patterns("__pycache__"))
    for path, (before, after) in planned.items():
        if before == after:
            continue
        print("".join(difflib.unified_diff(
            before.splitlines(True), after.splitlines(True), str(path), str(path), n=1)))
        if options.apply:
            shutil.copy2(path, path.with_name(f"{path.name}.bak-{stamp}-youtube"))
            path.write_text(after)
    if not copy_needed and all(before == after for before, after in planned.values()):
        print("Already installed. Nothing to change.")
    elif not options.apply:
        print("Preview only. Add --apply to make these changes.")


if __name__ == "__main__":
    main()
