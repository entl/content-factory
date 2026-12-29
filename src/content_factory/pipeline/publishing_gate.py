"""Asks the calendar about a publishing thread, with what the store holds."""

from datetime import datetime

from content_factory.pipeline.publishing_calendar import (
    PublishingCalendar,
    SentDraft,
    SerialQueue,
    Slot,
    Waiting,
)
from content_factory.serials import Serials
from content_factory.storage.records import NewStepRun
from content_factory.storage.repositories import OpenStore, Store


class PublishingGate:
    def __init__(
        self, open_store: OpenStore, serials: Serials, calendar: PublishingCalendar
    ) -> None:
        self._open_store = open_store
        self._serials = serials
        self._calendar = calendar

    def slot(self, run: NewStepRun, now: datetime) -> Slot:
        """Whether the publishing run may go on now.

        A run that started and can send nothing any more is never held: it only
        records or asks about what happened.
        """
        assert run.serial_id is not None and run.episode_id is not None
        queues = self._queues()
        with self._open_store() as store:
            if _can_send_nothing(store, run):
                return Slot(now=True)
            episode = store.episodes.get_by_id(run.episode_id)
            assert episode is not None
            drafts = _drafts(store)
        # An approved episode has not changed since its approval.
        waiting = Waiting(run.serial_id, episode.number, episode.updated_at)
        return self._calendar.slot(waiting, now=now, drafts=drafts, serials=queues)

    def _queues(self) -> list[SerialQueue]:
        queues = []
        for opened in self._serials.open_serials():
            serial_id = opened.serial.id
            paused = {each.id for each in self._serials.paused_episodes(serial_id)}
            with self._open_store() as store:
                episodes = store.episodes.list_for_serial(serial_id)
            approved = tuple(
                each.number
                for each in episodes
                if each.status == "approved" and each.id not in paused
            )
            queues.append(SerialQueue(serial_id, opened.paused, approved))
        return queues


def _can_send_nothing(store: Store, work: NewStepRun) -> bool:
    run = store.step_runs.find(work)
    if run is None:
        return False
    if run.finished_at is not None:
        return True
    assert work.episode_id is not None
    attempt = store.draft_attempts.latest(work.episode_id)
    return attempt is not None and attempt.state != "refused"


def _drafts(store: Store) -> list[SentDraft]:
    """Every draft that was sent or may have been."""
    publications = store.publications.list_all()
    confirmed = {
        each.episode_id for each in publications if each.published_at is not None
    }
    sent = [(each.episode_id, each.draft_sent_at) for each in publications]
    sent += [
        (each.episode_id, each.started_at)
        for each in store.draft_attempts.list_possible()
    ]
    return [
        SentDraft(episode_id, at, episode_id in confirmed) for episode_id, at in sent
    ]
