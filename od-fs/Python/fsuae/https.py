"""FS-UAE's HTTPS client: every network call goes through a session from new_session().

A session (requests') sets in one place:

- Certificates: the operating system's, through a truststore.SSLContext on the session's adapter
  (the system's verifier on macOS and Windows; on Linux and other Unix systems OpenSSL with the
  distribution's CA file, which truststore looks for in the usual places). Where no CA file is
  found, certifi's bundle is used instead. A CA file in REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE is
  trusted too (requests' own). ssl itself is left as it is for the rest of the process (no
  truststore.inject_into_ssl()).
- The user agent, FS-UAE/<version> (<operating system>; <architecture>), such as
  FS-UAE/5.0.8 (Linux; x86-64), the same form as FS-UAE Launcher's.
- Timeouts: a request that is given none gets the session's (DEFAULT_TIMEOUT unless new_session is
  given another), instead of requests' default of waiting forever.
- Retries of idempotent requests (RETRIES); other requests, such as a POST, are sent once.
- Proxies: requests' own, from the environment (http_proxy, https_proxy, no_proxy) and on Windows
  and macOS from the system's settings.

Errors are requests' (requests.RequestException and its subclasses: ConnectionError, Timeout,
SSLError ...). An answer with an error status is returned, not raised, except by download().

download() is FS-UAE's way to download a file: it streams a URL into an open file, with progress
and cancelling, and has the shape of fsgameutil's Fetch, so it can be passed to fsgameutil as it
is.
"""

import os
import platform
import re
import ssl
import sys
from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Any, BinaryIO, Self

import certifi
import requests
import truststore
from requests.adapters import HTTPAdapter
from urllib3.connectionpool import ConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.exceptions import TimeoutError as Urllib3TimeoutError
from urllib3.response import BaseHTTPResponse
from urllib3.util.retry import Retry

PRODUCT = "FS-UAE"

# Seconds to connect and to wait for each read (a float for both, or connect and read).
Timeout = float | tuple[float, float]
DEFAULT_TIMEOUT: Timeout = (10.0, 30.0)

# Idempotent requests are tried again this many times when the connection fails or closes without
# an answer, or the server answers one of RETRY_STATUSES, after 0, 1, 2 ... seconds (BACKOFF_FACTOR,
# doubled each time after the second try). A request that times out is not tried again (a slow
# server stays slow, and the timeout is then about how long a caller waits), and other requests
# (POST) are sent once. Retry-After is left to the caller.
RETRIES = 3
RETRY_STATUSES = frozenset({502, 503, 504})
BACKOFF_FACTOR = 0.5
IDEMPOTENT_METHODS = Retry.DEFAULT_ALLOWED_METHODS

# Where truststore (0.10.5, _openssl.py) looks for a CA file on Linux when OpenSSL's own default
# paths have none; keep in step with it when updating truststore.
CA_FILE_CANDIDATES = [
    "/etc/ssl/cert.pem",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/pki/tls/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/ca-bundle.pem",
]
HASHED_CERT_FILE_NAME = re.compile(r"^[0-9a-fA-F]{8}\.[0-9]$")


def package_version() -> str:
    """FS-UAE's version (FSAPP_PACKAGE_VERSION, which fsuae sets; 0.0.0 without it)."""
    return os.environ.get("FSAPP_PACKAGE_VERSION", "0.0.0")


# The operating systems (sys.platform) and architectures (platform.machine(), lowercase) by the
# names FS-UAE's downloads use; others are given as they are.
OS_NAMES = {"linux": "Linux", "win32": "Windows", "darwin": "macOS"}
ARCH_NAMES = {"x86_64": "x86-64", "amd64": "x86-64", "aarch64": "ARM64", "arm64": "ARM64"}


def platform_comment(system: str = sys.platform, machine: str | None = None) -> str:
    """The user agent's comment: the operating system and the architecture, such as `Linux;
    x86-64`."""
    if machine is None:
        machine = platform.machine()
    os_name = OS_NAMES.get(system) or _token(platform.system() or system)
    arch = ARCH_NAMES.get(machine.lower()) or _token(machine)
    return f"{os_name}; {arch}"


def _token(text: str) -> str:
    """Text that cannot end the user agent's comment, or "unknown"."""
    return re.sub(r"[^A-Za-z0-9._-]", "", text) or "unknown"


def user_agent() -> str:
    """FS-UAE/<version> (<operating system>; <architecture>)."""
    return f"{PRODUCT}/{package_version()} ({platform_comment()})"


def new_session(timeout: Timeout = DEFAULT_TIMEOUT) -> requests.Session:
    """A session for one task (requests' sessions are not to be shared between threads), with
    `timeout` for the requests that are given none. Close it when done (or use it in a with)."""
    session = requests.Session()
    session.headers["User-Agent"] = user_agent()
    adapter = _Adapter(ssl_context(), timeout)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


# The size of the pieces download() reads and writes, and between its progress calls.
DOWNLOAD_CHUNK_SIZE = 64 * 1024


def download(
    url: str,
    file: BinaryIO,
    progress: Callable[[int, int | None], None] | None = None,
    *,
    session: requests.Session | None = None,
) -> None:
    """Downloads `url` into `file`, as it is sent (no content encoding), with a session from
    new_session() unless one is given. Calls `progress(done, total)` before the first piece and
    after each (`total` from Content-Length, None without it). An exception raised by `progress`
    (a cancel) ends the download and is passed on. Raises requests.HTTPError for an error status
    (404: its response's status_code), requests' other errors, and ValueError when fewer bytes come
    than Content-Length says. The file is left as far as it got: the caller decides what to keep
    (write to a temporary file, and rename it when done and checked)."""
    own_session = session is None
    if session is None:
        session = new_session()
    try:
        with session.get(url, stream=True, headers={"Accept-Encoding": "identity"}) as response:
            response.raise_for_status()
            length = response.headers.get("Content-Length")
            total = int(length) if length is not None and length.isdigit() else None
            done = 0
            if progress is not None:
                progress(done, total)
            for chunk in response.iter_content(DOWNLOAD_CHUNK_SIZE):
                file.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
            if total is not None and done != total:
                raise ValueError(f"got {done} bytes of {total} from {url}")
    finally:
        if own_session:
            session.close()


def ssl_context() -> ssl.SSLContext:
    """The context that verifies servers: truststore's, or one with certifi's bundle where the
    system has no CA file (on Linux and other Unix systems; macOS and Windows have their own
    verifier)."""
    if sys.platform in ("win32", "darwin") or system_ca_file_found():
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return ssl.create_default_context(cafile=certifi.where())


def system_ca_file_found() -> bool:
    """Whether truststore finds CA certificates on Linux: OpenSSL's default file or directory
    (SSL_CERT_FILE and SSL_CERT_DIR change them), or one of the usual files."""
    paths = ssl.get_default_verify_paths()
    if paths.cafile:
        return True
    if paths.capath and os.path.isdir(paths.capath):
        if any(HASHED_CERT_FILE_NAME.match(name) for name in os.listdir(paths.capath)):
            return True
    return any(os.path.isfile(path) for path in CA_FILE_CANDIDATES)


class _Retry(Retry):
    def increment(
        self,
        method: str | None = None,
        url: str | None = None,
        response: BaseHTTPResponse | None = None,
        error: Exception | None = None,
        _pool: ConnectionPool | None = None,
        _stacktrace: TracebackType | None = None,
    ) -> Self:
        if (method is not None and method.upper() not in IDEMPOTENT_METHODS) or _is_timeout(error):
            # No tries left: urllib3 raises the error, which requests turns into its own.
            no_retry = self.new(total=0, read=False)
            return Retry.increment(no_retry, method, url, response, error, _pool, _stacktrace)
        return super().increment(method, url, response, error, _pool, _stacktrace)


def _is_timeout(error: Exception | None) -> bool:
    # urllib3's NewConnectionError (a refused connection, for example) is a ConnectTimeoutError too.
    return isinstance(error, Urllib3TimeoutError) and not isinstance(error, NewConnectionError)


class _Adapter(HTTPAdapter):
    """requests' adapter with the session's SSL context (also through a proxy), its default
    timeout and its retries."""

    def __init__(self, context: ssl.SSLContext, timeout: Timeout) -> None:
        self._ssl_context = context
        self._timeout = timeout
        retry = _Retry(
            total=RETRIES,
            allowed_methods=IDEMPOTENT_METHODS,
            status_forcelist=RETRY_STATUSES,
            backoff_factor=BACKOFF_FACTOR,
            raise_on_status=False,
            respect_retry_after_header=False,
        )
        super().__init__(max_retries=retry)

    def init_poolmanager(
        self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any
    ) -> None:
        pool_kwargs["ssl_context"] = self._ssl_context
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)

    def proxy_manager_for(self, proxy: str, **proxy_kwargs: Any) -> Any:
        proxy_kwargs["ssl_context"] = self._ssl_context
        return super().proxy_manager_for(proxy, **proxy_kwargs)

    def cert_verify(self, conn: Any, url: str, verify: bool | str, cert: Any) -> None:
        super().cert_verify(conn, url, verify, cert)  # type: ignore[no-untyped-call]
        if verify is True:
            # requests would have urllib3 add certifi's bundle to the context (as CA file) for
            # every connection; the context has the certificates to trust.
            conn.ca_certs = None
            conn.ca_cert_dir = None

    def send(
        self,
        request: requests.PreparedRequest,
        stream: bool = False,
        timeout: None | float | tuple[float, float] | tuple[float, None] = None,
        verify: bool | str = True,
        cert: None | bytes | str | tuple[bytes | str, bytes | str] = None,
        proxies: Mapping[str, str] | None = None,
    ) -> requests.Response:
        # TODO: The offline setting, when there is one, refuses every connection here.
        if timeout is None:
            timeout = self._timeout
        return super().send(request, stream, timeout, verify, cert, proxies)
