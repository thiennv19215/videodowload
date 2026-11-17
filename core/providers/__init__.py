from core.providers.base import (
    BaseLinkProvider,
    BaseProvider,
    LinkProviderError,
    ProviderError,
)
from core.providers.douyin import DouyinLinkProvider, DouyinProvider
from core.providers.facebook import FacebookLinkProvider, FacebookProvider
from core.providers.generic import GenericProvider, YtDlpLinkProvider
from core.providers.rednote import RedNoteProvider
from core.providers.registry import (
    LinkProviderRegistry,
    ProviderRegistry,
    default_link_providers,
    default_providers,
)
from core.providers.tiktok import SssTikLinkProvider, TikTokProvider
from core.providers.youtube import YouTubeLinkProvider, YouTubeProvider

__all__ = [  # noqa: RUF022 - canonical names and compatibility aliases stay grouped.
    # Tên trực quan chuẩn mới
    "BaseProvider",
    "ProviderError",
    "ProviderRegistry",
    "TikTokProvider",
    "DouyinProvider",
    "FacebookProvider",
    "YouTubeProvider",
    "RedNoteProvider",
    "GenericProvider",
    "default_providers",
    # Aliases tương thích cũ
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
