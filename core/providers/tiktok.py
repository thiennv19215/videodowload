"""TikTok provider facade using the native TikTok web API adapter."""

from core.providers.tiktok_native import TikTokNativeProvider


class TikTokProvider(TikTokNativeProvider):
    """Native TikTok API provider used by the registry."""

    name = "tiktok-native"


# Import compatibility for older callers. This is no longer an SSSTik client.
SssTikLinkProvider = TikTokProvider

__all__ = ["TikTokProvider", "SssTikLinkProvider"]
