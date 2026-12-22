"""HTTP client for the Tipax API. Only urllib, no Django models.

The caller gives the addresses and the credentials. The password goes
only to token_url and the access token only to api_base_url. The
access token is kept in process memory and never in the database.
"""

import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlparse

from .errors import (
    TipaxAuthError,
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxNotConfiguredError,
    TipaxRequestRejectedError,
)

TIMEOUT_SECONDS = 30
EARLY_RENEW_SECONDS = 300
STATES_PATH = "/api/OM/v4/States"
CITIES_PATH = "/api/OM/v4/Cities"
SERVICES_PATH = "/api/OM/v4/Pricing/GetServicesList"
PRICING_PATH = "/api/OM/v4/Pricing"
ORDER_PATH = "/api/OM/v4/OmOrder"
TRACKING_PATH = "/api/OM/v4/Tracking/BySecondaryTraceCode"
CONTENTS_PATH = "/api/OM/v4/PackingType/GetPackagingContents"

_TOKENS = {}
_LOCK = threading.Lock()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it could carry the token elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(method, url, headers, body, timeout):
    """Send one request and return (status, body bytes).

    A network failure raises OSError (URLError is a subclass).
    """
    request = urllib.request.Request(
        url, data=body, headers=headers, method=method
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        finally:
            exc.close()


def clear_token_cache():
    with _LOCK:
        _TOKENS.clear()


def _require_https(url):
    parsed = urlparse(url or "")
    if parsed.scheme != "https" or not parsed.netloc:
        raise TipaxNotConfiguredError()
    return url


def _message(raw):
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = str(raw)
    try:
        payload = json.loads(text)
    except ValueError:
        return text
    if isinstance(payload, list):
        return "; ".join(str(item) for item in payload)
    if isinstance(payload, dict):
        for key in ("message", "title", "detail"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
    return text


TRACKING_CODES_PATH = "/api/OM/v4/Tracking/ByTrackingCode"
CANCEL_PATH = "/api/OM/v4/Parcels/Cancel"


class TipaxClient:
    def __init__(
        self,
        token_url,
        api_base_url,
        username,
        password,
        transport=None,
        clock=None,
    ):
        if not username or not password:
            raise TipaxNotConfiguredError()
        self.token_url = _require_https(token_url)
        base = _require_https(api_base_url)
        self.api_base_url = base.rstrip("/")
        self._username = username
        self._password = password
        self._transport = transport or urllib_transport
        self._clock = clock or time.monotonic
        digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
        self._key = (self.token_url, self.api_base_url, username, digest)

    def __repr__(self):
        return "<TipaxClient %s>" % self.api_base_url

    def get_states(self):
        return self._as_list(self.request("GET", STATES_PATH))

    def get_cities(self):
        return self._as_list(self.request("GET", CITIES_PATH))

    def get_services_list(self):
        return self._as_list(self.request("POST", SERVICES_PATH))

    def get_prices(self, package_inputs):
        body = {"packageInputs": package_inputs}
        data = self.request("POST", PRICING_PATH, body)
        return self._as_list(data)

    def get_packaging_contents(self):
        return self._as_list(self.request("GET", CONTENTS_PATH))

    def register_order(self, order):
        """Register parcels with one POST that is never retried.

        A lost answer may hide a registered order, so the caller must
        ask by secondary trace code before it sends the order again.
        """
        if not isinstance(order, dict):
            raise ValueError("order must be a dict.")
        data = self.request("POST", ORDER_PATH, order, idempotent=False)
        return self._as_dict(data)

    def get_tracking_by_secondary(self, secondary_trace_code):
        """Ask Tipax about a parcel by our own trace code.

        It only reads, so a network failure is retried once. The shape
        of the answer is not documented; it is returned as sent.
        """
        code = secondary_trace_code
        if not isinstance(code, str) or not code.strip():
            raise ValueError("secondary_trace_code is required.")
        path = TRACKING_PATH + "/" + quote(code.strip(), safe="")
        return self.request("POST", path, idempotent=True)

    def get_tracking_by_codes(self, tracking_codes):
        """Ask Tipax about several parcels by their tracking codes.

        It only reads, so a network failure is retried once. The answer
        is a list of records. It is empty when Tipax knows none of them.
        """
        codes = tracking_codes
        if not isinstance(codes, (list, tuple)) or not codes:
            raise ValueError("tracking_codes is required.")
        for code in codes:
            if not isinstance(code, str) or not code.strip():
                raise ValueError("tracking_codes is required.")
        body = [code.strip() for code in codes]
        data = self.request(
            "POST", TRACKING_CODES_PATH, body, idempotent=True
        )
        return self._as_list(data)

    def cancel_parcel(self, tracking_code):
        """Ask Tipax to cancel one parcel by its tracking code.

        Tipax answers with a short text, so the body is not parsed and
        any 2xx answer counts. A lost answer is never retried because
        the caller must not guess whether the parcel was cancelled.
        """
        code = tracking_code
        if not isinstance(code, str) or not code.strip():
            raise ValueError("tracking_code is required.")
        path = CANCEL_PATH + "/" + quote(code.strip(), safe="")
        return self.request("PUT", path, idempotent=False, parse=False)

    def request(self, method, path, body=None, idempotent=None, parse=True):
        """Call the API. Only idempotent requests are retried after a
        network failure. By default only GET is idempotent.
        When parse is False, any 2xx body is returned unparsed.
        """
        method = method.upper()
        if idempotent is None:
            idempotent = method == "GET"
        url = self.api_base_url + path
        data = self._encode(body)
        token = self._get_token()
        relogged = False
        net_failures = 0
        while True:
            try:
                status, raw = self._call(method, url, data, token)
            except OSError as exc:
                net_failures += 1
                if idempotent and net_failures < 2:
                    continue
                raise self._net_error(exc)
            if status == 401:
                if relogged:
                    raise self._fail(TipaxAuthError, status, raw, token)
                self._forget_token(token)
                token = self._login()
                relogged = True
                continue
            if parse:
                return self._unwrap(status, raw, token)
            return self._unwrap_text(status, raw, token)

    def _call(self, method, url, data, token=None):
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = "Bearer " + token
        return self._transport(method, url, headers, data, TIMEOUT_SECONDS)

    def _login(self):
        data = self._encode(
            {
                "username": self._username,
                "password": self._password,
                "grant_type": "password",
            }
        )
        failures = 0
        while True:
            try:
                status, raw = self._call("POST", self.token_url, data)
                break
            except OSError as exc:
                failures += 1
                if failures >= 2:
                    raise self._net_error(exc)
        if status != 200:
            auth = status in (400, 401, 403)
            cls = TipaxAuthError if auth else TipaxBadResponseError
            raise self._fail(cls, status, raw)
        payload = self._parse_json(raw)
        inner = payload.get("data") if isinstance(payload, dict) else None
        token = inner.get("access_token") if isinstance(inner, dict) else None
        if not isinstance(token, str) or not token:
            raise self._fail(
                TipaxBadResponseError, status, "login without access_token"
            )
        expires_at = self._expiry(inner.get("expires_in"))
        with _LOCK:
            _TOKENS[self._key] = (token, expires_at)
        return token

    def _expiry(self, expires_in):
        valid = isinstance(expires_in, (int, float))
        if not valid or isinstance(expires_in, bool) or expires_in <= 0:
            return None
        return self._clock() + max(expires_in - EARLY_RENEW_SECONDS, 0)

    def _get_token(self):
        with _LOCK:
            cached = _TOKENS.get(self._key)
        if cached:
            token, expires_at = cached
            if expires_at is None or self._clock() < expires_at:
                return token
        return self._login()

    def _forget_token(self, token):
        with _LOCK:
            cached = _TOKENS.get(self._key)
            if cached and cached[0] == token:
                del _TOKENS[self._key]

    def _unwrap(self, status, raw, token):
        if not 200 <= status < 300:
            raise self._fail(TipaxRequestRejectedError, status, raw, token)
        if not raw.strip():
            return None
        payload = self._parse_json(raw)
        if isinstance(payload, dict):
            if "isSuccess" in payload:
                if payload["isSuccess"] is True:
                    return payload.get("data")
                raise self._fail(
                    TipaxRequestRejectedError, status, raw, token
                )
            if "result" in payload and "totalCount" in payload:
                return payload["result"]
        return payload

    def _unwrap_text(self, status, raw, token):
        """Accept a 2xx answer unless its body says it failed.

        The body is a short text. Only a JSON object with isSuccess
        set to false is refused. Any other body counts as success.
        """
        if not 200 <= status < 300:
            raise self._fail(
                TipaxRequestRejectedError, status, raw, token
            )
        if self._says_failed(raw):
            raise self._fail(
                TipaxRequestRejectedError, status, raw, token
            )
        return raw

    @staticmethod
    def _says_failed(raw):
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            return False
        return (
            isinstance(payload, dict)
            and payload.get("isSuccess") is False
        )

    def _parse_json(self, raw):
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise self._fail(
                TipaxBadResponseError, None, "response is not JSON"
            ) from None

    @staticmethod
    def _encode(body):
        if body is None:
            return None
        return json.dumps(body).encode("utf-8")

    def _fail(self, cls, status, raw, *secrets):
        message = _message(raw)
        for secret in (self._password,) + secrets:
            if secret:
                message = message.replace(secret, "***")
        error = cls()
        error.upstream_status = status
        error.upstream_message = message[:300]
        return error

    @staticmethod
    def _net_error(exc):
        error = TipaxNetworkError()
        error.upstream_message = type(exc).__name__
        return error

    @staticmethod
    def _as_list(data):
        is_list = isinstance(data, list)
        if not is_list or not all(isinstance(i, dict) for i in data):
            raise TipaxBadResponseError()
        return data

    @staticmethod
    def _as_dict(data):
        if not isinstance(data, dict):
            raise TipaxBadResponseError()
        return data