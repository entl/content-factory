"""When an analysis is due and how its findings change the trends."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.result import Update, findings
from content_factory.trends.batch import Place, TrendWrite
from content_factory.trends.errors import InvalidTrend
from content_factory.trends.identity import identity
from content_factory.trends.merge import returned, updated
from content_factory.trends.model import Stage, Trend, TrendListing

INTERVAL = timedelta(days=3)


def next_due(
    now: datetime, last_ended: datetime | None, plan_wait: datetime | None
) -> datetime:
    """When the next scheduled analysis is due; never before a plan wait ends."""
    due = now if last_ended is None else last_ended + INTERVAL
    return due if plan_wait is None else max(due, plan_wait)


def is_due(now: datetime, last_ended: datetime | None) -> bool:
    return next_due(now, last_ended, None) <= now


def writes_for(
    result: Mapping[str, Any], trends: TrendListing, today: date
) -> tuple[TrendWrite, ...]:
    """What the result changes. Raises `RefusedResult` for all of it or none."""
    try:
        found = findings(result, today)
        names = [identity(each.name) for each in found.updates]
        names += [each.identity for each in found.additions]
        if len(set(names)) != len(names):
            raise RefusedResult("two entries are about one trend")
        active = {trend.identity: trend for trend in trends.active}
        archived = {trend.identity: trend for trend in trends.archived}
        if active.keys() - {identity(each.name) for each in found.updates}:
            raise RefusedResult("an active trend has no update")
        return (
            *(_updated(each, active) for each in found.updates),
            *(_added(each, active, archived) for each in found.additions),
        )
    except InvalidTrend as error:
        raise RefusedResult(str(error)) from None


def linkable_trends(
    trends: TrendListing, writes: Sequence[TrendWrite]
) -> dict[str, str]:
    """The rising and peak trends once `writes` are made: names by identity."""
    active = {trend.identity: trend for trend in trends.active}
    for write in writes:
        if write.place is Place.ARCHIVED:
            active.pop(write.trend.identity, None)
        else:
            active[write.trend.identity] = write.trend
    return {
        key: trend.name
        for key, trend in active.items()
        if trend.stage in (Stage.RISING, Stage.PEAK)
    }


def _updated(update: Update, active: Mapping[str, Trend]) -> TrendWrite:
    trend = active.get(identity(update.name))
    if trend is None:
        raise RefusedResult("an update names a trend that is not active")
    if set(update.changes.evidence) <= set(trend.evidence):
        raise RefusedResult("an update has no new evidence")
    place = Place.ARCHIVED if update.archive else Place.UPDATED
    return TrendWrite(updated(trend, update.changes), place)


def _added(
    addition: Trend, active: Mapping[str, Trend], archived: Mapping[str, Trend]
) -> TrendWrite:
    if addition.identity in active:
        raise RefusedResult("an addition names a trend that is active")
    earlier = archived.get(addition.identity)
    if earlier is None:
        return TrendWrite(addition, Place.NEW)
    return TrendWrite(returned(earlier, addition), Place.RETURNED)
