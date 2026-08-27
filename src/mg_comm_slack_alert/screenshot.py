"""Ports Framework\\TakeScreenshot.xaml — a real (not stub) screen capture
that fires on every failed Process-Transaction attempt, wrapped in a
swallow-and-warn TryCatch in the source (see docs/behavior_map.md §3-4).

Uses Pillow's ImageGrab (a plain Windows desktop screen-grab) instead of
UiPath's UI-automation-based TakeScreenshot activity — see
docs/migration_map.md for why this is a deliberate, low-risk deviation
(the source captures "the whole screen" with no target element either, and
this process does no UI automation, so there is nothing UI-automation-
specific to replicate).
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from . import constants


def take_screenshot_best_effort(logger: logging.Logger, base_dir: Path) -> None:
    """Mirrors the source's own swallow-and-Warn wrapper — a failure here
    (e.g. no display attached, missing Pillow screen-grab backend) must
    never affect the outer retry loop."""
    try:
        from PIL import ImageGrab

        folder = base_dir / constants.SCREENSHOT_FOLDER_NAME
        folder.mkdir(parents=True, exist_ok=True)
        # Source filename: Path.Combine(in_Folder, "ExceptionScreenshot_" +
        # Now.ToString("yyMMdd.hhmmss") + ".png") — "hh" is .NET's 12-hour
        # clock; %I is the Python equivalent.
        filename = f"ExceptionScreenshot_{datetime.now():%y%m%d.%I%M%S}.png"
        path = folder / filename
        image = ImageGrab.grab()
        image.save(path)
        logger.info("Screenshot saved at: %s", path)
    except Exception as exc:  # noqa: BLE001 - matches source's swallow-and-Warn TryCatch
        logger.warning("Failed to take screenshot: %s", exc)
