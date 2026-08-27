"""Slack Web API wrapper (chat.postMessage via bot token). Four of the five
call sites in the source swallow failures silently (log only, never fail the
business process); one does not (see docs/behavior_map.md §8). That
swallow-vs-propagate decision is made by the caller (process.py, main.py),
not here, so this client always raises normally on error.
"""
from __future__ import annotations

import logging

import requests

_POST_MESSAGE_URL = "https://slack.com/api/chat.postMessage"
_TIMEOUT_SECONDS = 10.0


class SlackError(RuntimeError):
    pass


class SlackClient:
    def __init__(
        self,
        bot_token: str,
        session: requests.Session | None = None,
        dry_run: bool = False,
        logger: logging.Logger | None = None,
    ):
        self._bot_token = bot_token
        self._session = session or requests.Session()
        self._dry_run = dry_run
        self._logger = logger or logging.getLogger(__name__)

    def send_message(self, channel_id: str, text: str, force_live: bool = False) -> None:
        if self._dry_run and not force_live:
            self._logger.info(
                "[DRY RUN] would send Slack message to %s: %s", channel_id, text
            )
            return
        response = self._session.post(
            _POST_MESSAGE_URL,
            headers={"Authorization": f"Bearer {self._bot_token}"},
            json={"channel": channel_id, "text": text},
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        body = response.json()
        if not body.get("ok"):
            raise SlackError(f"Slack API error: {body.get('error')}")
