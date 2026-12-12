"""Test bootstrap.

The integration tests import ``crawler.vindhya_crawler`` which imports the
rest of the repository (SafeFetcher, URLFrontier, ...).  In the real
repository those modules exist and are used as-is.  When a module cannot be
imported (e.g. running these tests outside the repo) a minimal stand-in is
installed so the file still imports.  Tests never rely on the stand-ins'
behaviour: every dependency is replaced by a fake from ``tests/fakes.py``.
"""

import enum
import importlib
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _ensure_package(name):
    if name in sys.modules:
        return

    try:
        importlib.import_module(name)
    except ImportError:
        module = types.ModuleType(name)
        module.__path__ = []
        sys.modules[name] = module


def _install(name, **attrs):
    try:
        importlib.import_module(name)
        return
    except ImportError:
        pass

    parent = name.rpartition(".")[0]

    if parent:
        _ensure_package(parent)

    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module


class _Unused:
    def __init__(self, *args, **kwargs):
        raise RuntimeError("stand-in class: inject a fake instead")


class _FetchError(Exception):
    pass


class _RequestPolicyError(_FetchError):
    pass


class _FilterDecision(enum.Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    REVIEW = "review"


def _domain_key(url):
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


_install("config.database", INDEX_DATABASE_PATH=":memory:")
_install("frontier.url_frontier", URLFrontier=_Unused)
_install(
    "crawler.fetcher",
    SafeFetcher=_Unused,
    FetchError=_FetchError,
    RequestPolicyError=_RequestPolicyError,
)
_install("crawler.robots", RobotsManager=_Unused)
_install("crawler.politeness", PolitenessManager=_Unused)
_install("crawler.domains", domain_key=_domain_key)
_install("parser.html_parser", HTMLParser=_Unused)
_install("engine.index", VindhyaIndex=_Unused)
_install(
    "content_filter.student_filter",
    StudentContentFilter=_Unused,
    FilterDecision=_FilterDecision,
)
_install("content_filter.moderation_store", ModerationStore=_Unused)
