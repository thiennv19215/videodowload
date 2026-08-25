import logging
import os
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.providers.base import BaseLinkProvider, LinkProviderError
from core.providers.douyin import DouyinLinkProvider
from core.providers.facebook import FacebookLinkProvider
from core.providers.generic import YtDlpLinkProvider
from core.providers.tiktok import SssTikLinkProvider
from core.providers.youtube import YouTubeLinkProvider

logger = logging.getLogger(__name__)
_provider_executor = ThreadPoolExecutor(
    max_workers=max(2, int(os.getenv("LINK_PROVIDER_WORKERS", "8"))),
    thread_name_prefix="link-provider",
)


class LinkProviderRegistry:
    """Registry có thứ tự ưu tiên, cho phép thêm nhiều bên tích hợp tải."""

    def __init__(self, providers: Iterable[BaseLinkProvider] | None = None) -> None:
        self.providers = list(
            providers
            or [
                SssTikLinkProvider(),
                DouyinLinkProvider(),
                FacebookLinkProvider(),
                YouTubeLinkProvider(),
                YtDlpLinkProvider(),
            ]
        )

    def register(self, provider: BaseLinkProvider, priority: int = 0) -> None:
        self.providers.insert(max(0, priority), provider)

    def candidates(self, url: str) -> list[BaseLinkProvider]:
        return [provider for provider in self.providers if provider.can_handle(url)]

    def extract(self, url: str) -> dict:
        failures: list[str] = []
        candidates = self.candidates(url)
        handled_groups: set[str] = set()

        for provider in candidates:
            group_name = provider.parallel_group
            if group_name:
                if group_name in handled_groups:
                    continue
                handled_groups.add(group_name)
                group = [item for item in candidates if item.parallel_group == group_name]
                futures = {
                    _provider_executor.submit(item.extract, url): item
                    for item in group
                }
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        info = future.result()
                        if not isinstance(info, dict):
                            raise LinkProviderError("Provider trả dữ liệu không hợp lệ")
                        info.setdefault("_link_provider", item.name)
                        for pending in futures:
                            if pending is not future:
                                pending.cancel()
                        return info
                    except Exception as exc:
                        logger.warning("Link provider %s failed: %s", item.name, exc)
                        failures.append(item.name)
                continue

            try:
                info = provider.extract(url)
                if not isinstance(info, dict):
                    raise LinkProviderError("Provider trả dữ liệu không hợp lệ")
                info.setdefault("_link_provider", provider.name)
                return info
            except Exception as exc:
                logger.warning("Link provider %s failed: %s", provider.name, exc)
                failures.append(provider.name)
        detail = ", ".join(dict.fromkeys(failures)) or "không có provider phù hợp"
        raise LinkProviderError(f"Không thể bóc link tải; provider thất bại: {detail}")

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        for provider in self.providers:
            if hasattr(provider, "can_handle_channel") and provider.can_handle_channel(url):
                try:
                    result = provider.extract_channel(url, limit=limit)
                    if isinstance(result, dict) and result.get("entries"):
                        return result
                except Exception as exc:
                    logger.warning("Provider %s failed channel extraction for %s: %s", provider.name, url, exc)
        return None

    def snapshot(self) -> list[dict]:
        return [
            {"name": provider.name, "platform": provider.platform}
            for provider in self.providers
        ]


default_link_providers = LinkProviderRegistry()
