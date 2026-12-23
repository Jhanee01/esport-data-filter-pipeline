"""Per-block signal switch: turn a venue's turnus off and the engine skips its offers.

The Turnus státusz view writes the file and the engine reads it on every cycle. The read is
cached by the file's modification time, so a change takes effect without a restart, also in
a pipeline that runs in another process.

`block_filter.json` holds only the blocks that are switched off:

    {"Wembley": [8, 9], "Etihad": [7]}

A missing file or a missing entry means the block is on.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


class BlockFilter:
    def __init__(self, path: Path):
        self.path = path
        self._mtime: float | None = None
        self._off: dict[str, set[int]] = {}

    def _load(self) -> dict[str, set[int]]:
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:  # no file: every block is on
            self._mtime, self._off = None, {}
            return self._off
        if mtime != self._mtime:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self._off = {venue: {int(t) for t in turnuses} for venue, turnuses in raw.items()}
            except (OSError, ValueError, TypeError, AttributeError) as e:
                # a half-written or damaged file: keep the last good state
                log.warning("block filter unreadable (%s), keeping the previous state", e)
                return self._off
            self._mtime = mtime
        return self._off

    def is_on(self, venue: str, turnus: int) -> bool:
        return turnus not in self._load().get(venue, ())

    def off_blocks(self) -> set[tuple[str, int]]:
        return {(venue, t) for venue, turnuses in self._load().items() for t in turnuses}

    def set_on(self, venue: str, turnus: int, on: bool) -> None:
        """Switch one block and save. The file is replaced in one step, never half-written."""
        off = {venue_: set(turnuses) for venue_, turnuses in self._load().items()}
        if on:
            off.get(venue, set()).discard(turnus)
        else:
            off.setdefault(venue, set()).add(turnus)
        data = {venue_: sorted(turnuses) for venue_, turnuses in sorted(off.items()) if turnuses}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        self._mtime = None  # read it back on the next call
