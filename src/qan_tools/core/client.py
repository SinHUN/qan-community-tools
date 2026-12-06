"""Small, sequential HTTP adapter for verified read-only REST endpoints."""

import json
import math
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from qan_tools.core.errors import QanError, RetryLaterError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import address, hex_bytes, integer, utc_timestamp


class _UnavailableResponse(Exception):
    """A documented response field is temporarily null."""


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

    def _get(self, path, *, expected=None):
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
                if expected:
                    field, kind = expected
                    if field not in result:
                        raise QanError(f"API response is missing {field} at {path}")
                    if result[field] is None:
                        raise _UnavailableResponse(field)
                    if not isinstance(result[field], kind):
                        raise QanError(f"API returned invalid {field} at {path}")
                return result
            except HTTPError as exc:
                code = exc.code
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
                if code not in {429, 500, 502, 503, 504}:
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
                    raise RetryLaterError(
                        "Server requests a retry after more than 60 seconds; try later"
                    ) from exc
                if attempt == self.retries:
                    if code == 429 or retry_after:
                        raise RetryLaterError(
                            f"API HTTP {code}; retry budget exhausted; try later"
                        ) from exc
                    raise QanError(f"API HTTP {code} at {path}") from exc
                self._sleep(delay)
            except (
                URLError,
                TimeoutError,
                OSError,
                HTTPException,
                _UnavailableResponse,
            ) as exc:
                if attempt == self.retries:
                    if isinstance(exc, _UnavailableResponse):
                        raise QanError(
                            f"API returned unavailable {exc} at {path}"
                        ) from exc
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
        return self._get(
            f"/getBlockByNumber/{number}/{str(full).lower()}/", expected=("Block", dict)
        )["Block"]

    def receipts(self, number):
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise QanError("Block number must be a nonnegative integer")
        return self._get(
            f"/getBlockReceipts/{number}/", expected=("TransactionReceipts", list)
        )["TransactionReceipts"]

    def balance(self, value, number):
        path = f"/getBalance/{address(value)}/?BlockNumber={integer(number, 'block')}"
        return integer(self._get(path).get("Balance"), "Balance")

    def bytecode(self, value, number):
        path = f"/getCode/{address(value)}/?BlockNumber={integer(number, 'block')}"
        return hex_bytes(self._get(path).get("Bytecode"), "Bytecode")

    def xlink_expiry(self, value):
        data = self._get(f"/xlinkValid/{address(value)}/")
        if "Validity" not in data:
            raise QanError("XLINK response is missing Validity")
        raw = data["Validity"]
        return None if raw in (None, "<nil>") else utc_timestamp(raw)
