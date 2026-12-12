
from urllib.parse import urlsplit


class DomainAllowlist:
    """
    Strict hostname allowlist.

    Only exact hostnames explicitly present in the
    approved seed URLs are permitted.

    Subdomains are NOT automatically approved.
    """

    def __init__(self, approved_urls):
        self.allowed_hosts = set()

        for url in approved_urls:
            self.allowed_hosts.add(
                self.normalize_host(url)
            )

        if not self.allowed_hosts:
            raise ValueError(
                "The student domain allowlist cannot be empty"
            )

    @staticmethod
    def normalize_host(url):
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Invalid URL")

        try:
            parts = urlsplit(url.strip())

            if parts.scheme.lower() not in ("http", "https"):
                raise ValueError("Unsupported URL scheme")

            if not parts.hostname:
                raise ValueError("URL has no hostname")

            if parts.username or parts.password:
                raise ValueError("URL credentials are not allowed")

            port = parts.port

            expected_port = (
                443 if parts.scheme.lower() == "https" else 80
            )

            if port is not None and port != expected_port:
                raise ValueError("Non-standard ports are not allowed")

            hostname = (
                parts.hostname
                .rstrip(".")
                .encode("idna")
                .decode("ascii")
                .lower()
            )

            if not hostname:
                raise ValueError("Invalid hostname")

            return hostname

        except (ValueError, UnicodeError, AttributeError) as exc:
            raise ValueError(
                "Invalid allowlist URL: " + str(url)
            ) from exc

    def allows(self, url):
        try:
            hostname = self.normalize_host(url)
        except ValueError:
            return False

        if hostname in self.allowed_hosts:
            return True
        if hostname.startswith("www.") and hostname[4:] in self.allowed_hosts:
            return True
        if ("www." + hostname) in self.allowed_hosts:
            return True
        return False

    def require_allowed(self, url):
        if not self.allows(url):
            raise ValueError(
                "Website is not approved for student search: "
                + str(url)
            )

    def __contains__(self, url):
        return self.allows(url)

    def __len__(self):
        return len(self.allowed_hosts)
