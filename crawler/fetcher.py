import http.client
import ipaddress
import math
import socket
import ssl
try:
    import truststore
except ImportError:
    truststore = None

def _build_ssl_context():
    if truststore is not None:
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return ssl.create_default_context()

from urllib.parse import urljoin, urlsplit, urldefrag


class FetchError(Exception):
    pass


class HTTPStatusError(FetchError):

    def __init__(self, status, url):
        self.status = status
        self.url = url

        super().__init__(
            "HTTP status: " + str(status)
        )


class RequestPolicyError(FetchError):
    pass


class PinnedHTTPConnection(http.client.HTTPConnection):

    def __init__(self, host, port, ip, timeout):
        super().__init__(
            host,
            port,
            timeout=timeout
        )

        self.pinned_ip = ip

    def connect(self):
        self.sock = socket.create_connection(
            (self.pinned_ip, self.port),
            self.timeout
        )


class PinnedHTTPSConnection(http.client.HTTPSConnection):

    def __init__(self, host, port, ip, timeout):
        super().__init__(
            host,
            port,
            timeout=timeout,
            context=_build_ssl_context()
        )

        self.pinned_ip = ip

    def connect(self):
        sock = socket.create_connection(
            (self.pinned_ip, self.port),
            self.timeout
        )

        self.sock = self._context.wrap_socket(
            sock,
            server_hostname=self.host
        )


class SafeFetcher:

    def __init__(
        self,
        timeout=10,
        max_bytes=5 * 1024 * 1024,
        max_redirects=5,
        accepted_types=None
    ):

        # Validate timeout.
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError(
                "timeout must be a positive finite number"
            )

        # Validate response-size limit.
        if (
            isinstance(max_bytes, bool)
            or not isinstance(max_bytes, int)
            or max_bytes <= 0
        ):
            raise ValueError(
                "max_bytes must be a positive integer"
            )

        # Validate redirect limit.
        if (
            isinstance(max_redirects, bool)
            or not isinstance(max_redirects, int)
            or max_redirects < 0
        ):
            raise ValueError(
                "max_redirects must be a non-negative integer"
            )

        # Set default content types only when omitted.
        if accepted_types is None:
            accepted_types = (
                "text/html",
                "application/xhtml+xml"
            )

        # Require a non-empty collection of MIME types.
        if (
            not isinstance(
                accepted_types,
                (tuple, list, set, frozenset)
            )
            or not accepted_types
        ):
            raise ValueError(
                "accepted_types must be a non-empty collection"
            )

        normalized_types = []

        for content_type in accepted_types:

            if not isinstance(content_type, str):
                raise ValueError(
                    "Content types must be strings"
                )

            content_type = content_type.strip().lower()

            if (
                not content_type
                or content_type.count("/") != 1
                or any(character.isspace() for character in content_type)
            ):
                raise ValueError(
                    "Invalid content type"
                )

            normalized_types.append(content_type)

        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects
        self.accepted_types = tuple(normalized_types)

    @staticmethod
    def resolve_public_ip(host, port):

        try:
            results = socket.getaddrinfo(
                host,
                port,
                type=socket.SOCK_STREAM
            )

        except OSError as exc:
            raise FetchError(
                "DNS resolution failed"
            ) from exc

        if not results:
            raise FetchError(
                "No IP addresses found"
            )

        addresses = set()

        for result in results:

            try:
                address = result[4][0].split("%")[0]

                ip = ipaddress.ip_address(address)

            except (ValueError, IndexError, TypeError) as exc:
                raise FetchError(
                    "Invalid DNS response"
                ) from exc

            if not ip.is_global:
                raise FetchError(
                    "Private or non-public IP blocked"
                )

            addresses.add(str(ip))

        if not addresses:
            raise FetchError(
                "No IP addresses found"
            )

        return sorted(addresses)[0]

    def validate_url(self, url):

        try:

            if not isinstance(url, str) or not url:
                raise FetchError(
                    "Invalid URL"
                )

            if any(
                character.isspace() or ord(character) < 32
                for character in url
            ):
                raise FetchError(
                    "URL contains whitespace or control characters"
                )

            parts = urlsplit(url)

            scheme = parts.scheme.lower()

            if scheme not in ("http", "https"):
                raise FetchError(
                    "Unsupported URL scheme"
                )

            if not parts.hostname:
                raise FetchError(
                    "URL has no hostname"
                )

            if parts.username or parts.password:
                raise FetchError(
                    "URL credentials are not allowed"
                )

            host = parts.hostname.encode(
                "idna"
            ).decode("ascii").lower()

            expected_port = (
                443 if scheme == "https" else 80
            )

            # Do not treat an explicitly supplied port 0
            # as if the port had been omitted.
            port = (
                parts.port
                if parts.port is not None
                else expected_port
            )

            if port != expected_port:
                raise FetchError(
                    "Non-standard ports are not allowed"
                )

            ip = self.resolve_public_ip(
                host,
                port
            )

            return host, expected_port, ip

        except FetchError:
            raise

        except (ValueError, UnicodeError, TypeError) as exc:
            raise FetchError(
                "Invalid URL"
            ) from exc

    def fetch(self, url, before_request=None):

        visited = set()

        for redirect_number in range(
            self.max_redirects + 1
        ):

            url, _ = urldefrag(url)

            if url in visited:
                raise FetchError(
                    "Redirect loop detected"
                )

            visited.add(url)

            # Apply policy before contacting this URL.
            # This also runs for every redirect destination.
            if before_request is not None:

                try:
                    before_request(url)

                except RequestPolicyError:
                    raise

                except Exception as exc:
                    raise RequestPolicyError(
                        "Request rejected by policy: "
                        + str(exc)
                    ) from exc

            host, port, ip = self.validate_url(url)

            parts = urlsplit(url)

            path = parts.path or "/"

            if parts.query:
                path += "?" + parts.query

            connection = None

            try:

                if parts.scheme.lower() == "https":

                    connection = PinnedHTTPSConnection(
                        host,
                        port,
                        ip,
                        self.timeout
                    )

                else:

                    connection = PinnedHTTPConnection(
                        host,
                        port,
                        ip,
                        self.timeout
                    )

                connection.request(
                    "GET",
                    path,
                    headers={
                        "User-Agent": "VindhyaSearchBot/0.1",
                        "Accept": ", ".join(
                            self.accepted_types
                        ),
                        "Accept-Encoding": "identity",
                        "Connection": "close"
                    }
                )

                response = connection.getresponse()

                if response.status in (
                    301,
                    302,
                    303,
                    307,
                    308
                ):

                    location = response.getheader(
                        "Location"
                    )

                    response.close()

                    if not location:
                        raise FetchError(
                            "Redirect without Location header"
                        )

                    if redirect_number >= self.max_redirects:
                        raise FetchError(
                            "Too many redirects"
                        )

                    url = urljoin(
                        url,
                        location
                    )

                    continue

                if response.status != 200:
                    raise HTTPStatusError(
                        response.status,
                        url
                    )

                content_type = (
                    response.getheader(
                        "Content-Type",
                        ""
                    )
                    .split(";")[0]
                    .strip()
                    .lower()
                )

                if content_type not in self.accepted_types:
                    raise FetchError(
                        "Unsupported content type: "
                        + content_type
                    )

                content_length = response.getheader(
                    "Content-Length"
                )

                if content_length:

                    try:

                        if int(content_length) > self.max_bytes:
                            raise FetchError(
                                "Response too large"
                            )

                    except ValueError:
                        raise FetchError(
                            "Invalid Content-Length"
                        )

                body = response.read(
                    self.max_bytes + 1
                )

                if len(body) > self.max_bytes:
                    raise FetchError(
                        "Response too large"
                    )

                return {
                    "url": url,
                    "status": response.status,
                    "content_type": content_type,
                    "body": body
                }

            except FetchError:
                raise

            except Exception as exc:
                raise FetchError(
                    "Fetch failed: " + str(exc)
                ) from exc

            finally:

                if connection is not None:
                    connection.close()

        raise FetchError(
            "Redirect limit exceeded"
        )
