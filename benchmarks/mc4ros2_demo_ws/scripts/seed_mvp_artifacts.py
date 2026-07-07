#!/usr/bin/env python3
"""Copy MC4ROS2 demo seed artifacts into a session directory."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def copy_tree_contents(src: Path, dst: Path) -> None:
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        target = dst / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: seed_mvp_artifacts.py /tmp/mc4ros2-sessions/<session_id>", file=sys.stderr)
        return 2

    session_dir = Path(sys.argv[1]).expanduser().resolve()
    if not session_dir.exists() or not session_dir.is_dir():
        print(f"session directory not found: {session_dir}", file=sys.stderr)
        return 1

    seed_dir = Path(__file__).resolve().parents[1] / "mc4ros2_seed_artifacts"
    copy_tree_contents(seed_dir, session_dir)
    print(f"seeded MC4ROS2 MVP artifacts into {session_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
