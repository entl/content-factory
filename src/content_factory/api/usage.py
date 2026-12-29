"""This month's use of paid services."""

from content_factory.api.views import MonthlyUsage
from content_factory.pipeline.ports import Clock
from content_factory.storage.repositories import OpenStore


class UsageReader:
    def __init__(self, open_store: OpenStore, clock: Clock) -> None:
        self._open_store = open_store
        self._clock = clock

    def this_month(self) -> MonthlyUsage:
        month = f"{self._clock():%Y-%m}"
        with self._open_store() as store:
            rows = store.usage.list_month()
            providers = sorted({row.provider for row in rows})
            credits = {each: store.usage.month_credits(each) for each in providers}
        return MonthlyUsage(month, credits, rows)
