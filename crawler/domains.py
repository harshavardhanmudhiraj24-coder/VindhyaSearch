import ipaddress
from urllib.parse import urlsplit

import tldextract

# Use the bundled Public Suffix List.
# Never download the list automatically at runtime.
_EXTRACT = tldextract.TLDExtract(
    suffix_list_urls=(),
    include_psl_private_domains=True,
)

def domain_key(url):
    """
    Return the registered domain used for crawl-budget grouping.

    Examples:
        blog.example.com  -> example.com
        alice.github.io   -> alice.github.io
        127.0.0.1         -> 127.0.0.1
        localhost        -> localhost
    """
    try:
        parts = urlsplit(url)

        if parts.scheme.lower() not in ("http", "https"):
            raise ValueError("Unsupported URL scheme")

        hostname = parts.hostname

        if not hostname:
            raise ValueError("URL has no hostname")

        hostname = hostname.rstrip(".").lower()

        if not hostname:
            raise ValueError("Empty hostname")

        # Handle IP addresses separately.
        try:
            return str(ipaddress.ip_address(hostname))
        except ValueError:
            pass

        # Normalize internationalized domain names.
        try:
            hostname = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("Invalid internationalized hostname") from exc

        if hostname == "localhost":
            return hostname

        extracted = _EXTRACT(hostname)

        if extracted.registered_domain:
            return extracted.registered_domain.lower()

        # Fallback for unknown suffixes and single-label hostnames.
        return hostname

    except (TypeError, AttributeError) as exc:
        raise ValueError("Invalid URL") from exc
