import logging
import os
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.providers.base import BaseProvider, ProviderError
from core.providers.douyin import DouyinProvider
from core.providers.facebook import FacebookProvider
from core.providers.generic import GenericProvider
from core.providers.rednote import RedNoteProvider
from core.providers.tiktok import TikTokProvider
from core.providers.youtube import YouTubeProvider

logger = logging.getLogger(__name__)
_provider_executor = ThreadPoolExecutor(
    max_workers=max(2, int(os.getenv("LINK_PROVIDER_WORKERS", "8"))),
    thread_name_prefix="provider-worker",
)


class ProviderRegistry:
    """Registry quản lý thứ tự ưu tiên và điều phối các bộ bóc tách nền tảng."""

    def __init__(self, providers: Iterable[BaseProvider] | None = None) -> None:
        self.providers = list(
            providers
            or [
                TikTokProvider(),
                DouyinProvider(),
                FacebookProvider(),
                YouTubeProvider(),
                RedNoteProvider(),
                GenericProvider(),
            ]
        )

    def register(self, provider: BaseProvider, priority: int = 0) -> None:
        self.providers.insert(max(0, priority), provider)

    def candidates(self, url: str) -> list[BaseProvider]:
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
                            raise ProviderError("Provider trả dữ liệu không hợp lệ")
                        info.setdefault("_link_provider", item.name)
                        for pending in futures:
                            if pending is not future:
                                pending.cancel()
                        return info
                    except Exception as exc:  # noqa: BLE001 - provider isolation boundary.
                        logger.warning("Provider %s failed: %s", item.name, exc)
                        failures.append(f"{item.name}: {exc}")
                continue

            try:
                info = provider.extract(url)
                if not isinstance(info, dict):
                    raise ProviderError("Provider trả dữ liệu không hợp lệ")
                info.setdefault("_link_provider", provider.name)
                return info
            except Exception as exc:  # noqa: BLE001 - fall through to the next provider.
                logger.warning("Provider %s failed: %s", provider.name, exc)
                failures.append(f"{provider.name}: {exc}")
        detail = ", ".join(dict.fromkeys(failures)) or "không có provider phù hợp"
        raise ProviderError(f"Không thể bóc link tải; provider thất bại: {detail}")

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        for provider in self.providers:
            if provider.can_handle_channel(url):
                try:
                    result = provider.extract_channel(url, limit=limit)
                    if isinstance(result, dict) and result.get("entries"):
                        return result
                except Exception as exc:  # noqa: BLE001 - fall through to the next provider.
                    logger.warning("Provider %s failed channel extraction for %s: %s", provider.name, url, exc)
        return None

    def snapshot(self) -> list[dict]:
        return [
            {"name": provider.name, "platform": provider.platform}
            for provider in self.providers
        ]


default_providers = ProviderRegistry()

# Alias tương thích cũ
LinkProviderRegistry = ProviderRegistry
default_link_providers = default_providers
