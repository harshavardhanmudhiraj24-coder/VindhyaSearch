"""Compatibility import for the Vindhya Crawler 2.0 implementation."""

from crawler.vindhya_crawler import (
    VindhyaCrawler,
    RobotsDenied,
    DomainBudgetExceeded,
    AllowlistDenied,
    NoIndexableText,
)

__all__ = [
    "VindhyaCrawler",
    "RobotsDenied",
    "DomainBudgetExceeded",
    "AllowlistDenied",
    "NoIndexableText",
]
