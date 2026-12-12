# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The TUI's camera: shoot its scenes against a hub, or record that hub.

    uv run python -m mycelium.tui.shots --hub http://localhost:3000 --out shots/
    uv run python -m mycelium.tui.shots --hub http://localhost:3000 --record tests/tui/recorded

``--hub`` is the app's mock (``pnpm dev:mock``). ``pnpm tui:shots`` is a
wrapper that starts one first and turns the SVGs into PNGs.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

import httpx

from mycelium.tui.shots import camera, recorded
from mycelium.tui.shots.scenes import ROOMS, SCENES, Scene


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mycelium.tui.shots")
    parser.add_argument("--hub", required=True, help="the hub to shoot against")
    parser.add_argument("--out", type=Path, help="where the SVGs go")
    parser.add_argument("--record", type=Path, help="record the hub into this folder instead")
    parser.add_argument("scenes", nargs="*", help="only these scenes")
    args = parser.parse_args(argv)
    camera.utc_clock()
    if args.record:
        record(args.hub, args.record)
        sys.stdout.write(f"{args.record}\n")
        return 0
    if args.out is None:
        parser.error("give --out or --record")
    session = camera.session(args.hub, httpx.HTTPTransport())
    wanted = set(args.scenes)
    for scene in SCENES:
        if not wanted or scene.name in wanted:
            sys.stdout.write(f"{asyncio.run(camera.shoot(scene, session, args.out))}\n")
    return 0


def record(hub: str, where: Path) -> None:
    """Every read the scenes make, kept: shooting them is how they're found.
    Each room is opened on its own first, and each scene keeps only what it
    reads beyond that (:mod:`.recorded`)."""

    heard: recorded.Kept = {}

    def reads(scene: Scene, scratch: Path) -> recorded.Kept:
        recorder = recorded.Recorder(heard)
        asyncio.run(camera.shoot(scene, camera.session(hub, recorder), scratch))
        return recorder.kept

    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        rooms = {room: reads(Scene(f"opening-{room}", room=room), scratch) for room in ROOMS}
        scenes = {s.name: recorded.beyond(reads(s, scratch), rooms[s.room]) for s in SCENES}
    recorded.save(where, rooms, scenes)


if __name__ == "__main__":
    raise SystemExit(main())
