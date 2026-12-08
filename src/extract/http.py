"""One polite HTTP GET with bounded retries, shared by both extractors.

Status codes follow the Week 3 table: 429 and 5xx are retried with a wait,
other 4xx are our own bug and fail at once, network errors are retried.
"""
from __future__ import annotations

import email.utils
import logging
import time
from datetime import datetime, timezone

import requests

from src import config

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}


class ExtractionError(RuntimeError):
    """Raised when a source cannot be pulled after all attempts."""


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = config.USER_AGENT
    return session


def retry_after_seconds(header: str | None) -> float | None:
    """Read a Retry-After header given in seconds or as an HTTP date."""
    if not header:
        return None
    header = header.strip()
    if header.isdigit():
        return float(header)
    try:
        when = email.utils.parsedate_to_datetime(header)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def wait_before_retry(attempt: int, response: requests.Response | None) -> float:
    """Seconds to wait before the next attempt (attempt counts from 1)."""
    if response is not None and response.status_code == 429:
        hinted = retry_after_seconds(response.headers.get("Retry-After"))
        return min(hinted if hinted is not None else config.DEFAULT_429_WAIT_S, config.MAX_BACKOFF_S)
    return min(2 ** attempt, config.MAX_BACKOFF_S)   # 2, 4, 8, 16 ... seconds


def api_reason(response: requests.Response) -> str:
    """Open-Meteo explains errors in a JSON 'reason' field; fall back to the text."""
    try:
        return str(response.json().get("reason", response.text[:200]))
    except ValueError:
        return response.text[:200]


def get_with_retry(session: requests.Session, url: str, params: dict | None = None,
                   max_attempts: int = config.MAX_ATTEMPTS) -> tuple[requests.Response, int]:
    """GET a URL; return (response, attempts used) or raise ExtractionError."""
    last_problem = "no attempt made"
    for attempt in range(1, max_attempts + 1):
        response = None
        try:
            response = session.get(url, params=params,
                                   timeout=(config.CONNECT_TIMEOUT_S, config.READ_TIMEOUT_S))
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_problem = f"{type(exc).__name__}: {exc}"
        else:
            if response.status_code == 200:
                return response, attempt
            last_problem = f"HTTP {response.status_code}: {api_reason(response)}"
            if response.status_code not in RETRY_STATUS:
                raise ExtractionError(f"{url} failed without retry ({last_problem})")
        if attempt < max_attempts:
            wait = wait_before_retry(attempt, response)
            log.warning("attempt %d/%d failed (%s); waiting %.0f s", attempt, max_attempts,
                        last_problem, wait)
            time.sleep(wait)
    raise ExtractionError(f"{url} failed after {max_attempts} attempts ({last_problem})")
