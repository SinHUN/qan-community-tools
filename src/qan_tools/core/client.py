"""Small, sequential HTTP adapter for verified read-only REST endpoints."""

import json
import math
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET


class Client:
    """Fetch JSON with bounded retries, timeouts and polite request spacing.

    Retry-After is honored up to 60 seconds. A longer requested delay aborts
    the request instead of issuing an early retry. No signing APIs are exposed.
    """

    def __init__(
        self,
        base_url=TESTNET.rpc_url,
        *,
        timeout=20.0,
        retries=2,
        interval=0.2,
        opener=urlopen,
        sleep=time.sleep,
    ):
        try:
            parts = urlsplit(base_url)
            valid_host = parts.hostname is not None
            parts.port  # Validate malformed/out-of-range explicit ports.
        except ValueError as exc:
            raise QanError("Invalid RPC URL host or port") from exc
        if (
            parts.scheme not in {"http", "https"}
            or not valid_host
            or any(character.isspace() for character in base_url)
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise QanError(
                "RPC URL must be HTTP(S), without credentials, query or fragment"
            )
        if (
            not math.isfinite(timeout)
            or timeout <= 0
            or not math.isfinite(interval)
            or interval < 0
            or isinstance(retries, bool)
            or not isinstance(retries, int)
            or not 0 <= retries <= 5
        ):
            raise QanError(
                "Use a positive timeout, nonnegative interval and 0–5 retries"
            )
        self.base_url = base_url.rstrip("/")
        self.timeout, self.retries, self.interval = timeout, retries, interval
        self._opener, self._sleep = opener, sleep

    def _get(self, path):
        request = Request(
            self.base_url + path,
            headers={
                "Accept": "application/json",
                "User-Agent": "qan-community-tools/0.1.0.dev0",
            },
        )
        for attempt in range(self.retries + 1):
            self._sleep(self.interval)
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    result = json.load(response)
                if (
                    not isinstance(result, dict)
                    or "status" in result
                    or "error" in result
                ):
                    raise QanError("API returned an error or non-object response")
                return result
            except HTTPError as exc:
                code = exc.code
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
                if code not in {429, 500, 502, 503, 504} or attempt == self.retries:
                    raise QanError(f"API HTTP {code} at {path}") from exc
                delay = 2**attempt
                if retry_after:
                    try:
                        delay = max(delay, int(retry_after))
                    except ValueError:
                        try:
                            deadline = parsedate_to_datetime(retry_after)
                            delay = max(
                                delay, (deadline - datetime.now(UTC)).total_seconds()
                            )
                        except (TypeError, ValueError, OverflowError):
                            pass
                if delay > 60:
                    raise QanError(
                        "Server requests a retry after more than 60 seconds; try later"
                    ) from exc
                self._sleep(delay)
            except (URLError, TimeoutError, OSError) as exc:
                if attempt == self.retries:
                    raise QanError(f"API connection failed at {path}") from exc
                self._sleep(2**attempt)
            except (ValueError, UnicodeError) as exc:
                raise QanError(f"API returned invalid JSON at {path}") from exc
        raise AssertionError("unreachable")

    def chain_id(self):
        return self._get("/chainId/").get("ChainId")

    def latest_number(self):
        return self._get("/blockNumber/").get("BlockNumber")

    def block(self, number, *, full=True):
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise QanError("Block number must be a nonnegative integer")
        data = self._get(f"/getBlockByNumber/{number}/{str(full).lower()}/")
        block = data.get("Block")
        if not isinstance(block, dict):
            raise QanError(f"Block {number} is unavailable")
        return block

    def receipts(self, number):
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise QanError("Block number must be a nonnegative integer")
        receipts = self._get(f"/getBlockReceipts/{number}/").get("TransactionReceipts")
        if not isinstance(receipts, list):
            raise QanError(f"Receipts for block {number} are unavailable")
        return receipts
