"""
Legacy module proxying imports to the modular `core.providers` package.
Ensures 100% backward compatibility for all imports across the codebase.
"""

from core.providers import (
    BaseLinkProvider,
    DouyinLinkProvider,
    FacebookLinkProvider,
    LinkProviderError,
    LinkProviderRegistry,
    SssTikLinkProvider,
    YouTubeLinkProvider,
    YtDlpLinkProvider,
    default_link_providers,
)

__all__ = [
    "BaseLinkProvider",
    "LinkProviderError",
    "LinkProviderRegistry",
    "SssTikLinkProvider",
    "DouyinLinkProvider",
    "FacebookLinkProvider",
    "YouTubeLinkProvider",
    "YtDlpLinkProvider",
    "default_link_providers",
]
