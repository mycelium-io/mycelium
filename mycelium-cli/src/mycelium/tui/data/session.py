# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The TUI's line to the hub: every read and write it makes, as events.

Each call goes through the CLI's own request functions (``chat``, ``rooms``,
``memory``, ``board.tasks``) over one typed client, so the TUI asks the hub
exactly what ``mycelium room messages`` and the rest ask, with the same
credential (``client.typed_client``). Calls block; the app runs them in
worker threads, and they return events for the reducer rather than touching
any state. Every call's value comes back with no control character in its
text (:mod:`.clean`).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import MappingProxyType
from typing import TYPE_CHECKING

import httpx

from mycelium import agents, chat, files, memory, message_search, rooms, runners, search
from mycelium import schedules as schedule_reads
from mycelium import skills as skill_reads
from mycelium.board import tasks
from mycelium.exceptions import HubError
from mycelium.tui.data import clean, found, frames, lists, machines, pages, reads, roster
from mycelium.tui.state import events as ev
from mycelium.tui.state import find
from mycelium.tui.state.agents import Machine
from mycelium.tui.state.board import Waiting
from mycelium.tui.state.completion.mentions import Reach
from mycelium.tui.state.controls import Act
from mycelium.tui.state.find import Matches
from mycelium.tui.state.memory import Listing, Skill, Upload
from mycelium.tui.state.model import (
    Entry,
    Episode,
    Handle,
    MemoryKey,
    RoomListing,
    RoomName,
    Said,
)
from mycelium.tui.state.schedules import ScheduleAct
from mycelium.tui.state.search import Found

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from mycelium_backend_client import Client

#: How much of a room's history the first read takes.
HISTORY_PAGE = 200
#: How much of one thread its first read takes.
THREAD_PAGE = 500
#: How many messages find lists, newest first; it says how many more match.
FIND_LIMIT = 50


@clean.scrubbed_calls
class Session:
    """One person's connection, acting as ``handle``; read-only without one."""

    def __init__(
        self,
        client: Client,
        handle: Handle | None,
        clock: Callable[[], datetime] | None = None,
        *,
        here: Callable[[], str | None] = machines.here,
    ) -> None:
        self.client = client
        self.handle = handle
        self.clock = clock or (lambda: datetime.now(UTC))
        #: This computer's runner id; a shot's knows none (:mod:`.machines`).
        self.here = here

    def load(self, room: RoomName) -> ev.Loaded | ev.LoadFailed:
        """The room's newest page and what names its threads.

        A room's chat is its messages and the frames the room raised about
        them (pings, notices, coordination), as the app reads it: the history
        read for what was said, with its reactions and edits folded in, and
        the wire replay for the rest. The same message in both is one entry.
        """
        try:
            said = reads.talk(chat.history(self.client, room, HISTORY_PAGE).messages, room)
            now = self.clock()
            framed = [frames.frame(f, room, now) for f in chat.wire(self.client, room)]
            summaries = memory.summaries(self.client, room)
            room_members = rooms.members(self.client, room)
            settings = rooms.settings(self.client, room)
        except (HubError, httpx.HTTPError) as err:
            return ev.LoadFailed(room, _reason(err))
        entries = (*said, *(f for f in framed if isinstance(f, Entry)))
        return ev.Loaded(
            room=room,
            entries=entries,
            members=reads.members(room_members),
            names=reads.names(summaries),
            message_threads=reads.message_threads(summaries),
            settings=reads.settings(settings),
            waiting=self._waiting(room),
            memory_keys=frozenset(MemoryKey(s.key) for s in summaries),
        )

    def thread(self, room: RoomName, episode: Episode) -> ev.ThreadLoaded | ev.Problem:
        """Everything said in one thread, read when it's opened."""
        try:
            read = chat.history(self.client, room, THREAD_PAGE, episode=episode)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read the thread: {_reason(err)}")
        return ev.ThreadLoaded(episode, reads.talk(read.messages, room))

    def send(
        self, room: RoomName, text: str, episode: Episode | None
    ) -> ev.Arrived | ev.SendFailed:
        """Post ``text`` as this person, into the room or a thread. What the
        hub recorded comes back as the entry, so it draws before the stream
        echoes it, and the echo is the same id."""
        if self.handle is None:
            return ev.SendFailed("read-only, start it with --as <handle> to write", text)
        try:
            sent = chat.send(self.client, room, self.handle, text, episode=episode)
        except (HubError, httpx.HTTPError) as err:
            return ev.SendFailed(_reason(err), text)
        return ev.Arrived(reads.said(sent, room))

    def rooms(self) -> list[RoomListing] | ev.Problem:
        """The rooms this person can open, the one active last first, as the
        app lists them."""
        try:
            listed = rooms.list_rooms(self.client, viewer=self.handle)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't list the rooms: {_reason(err)}")
        return reads.recent_rooms(listed)

    def board(self, room: RoomName) -> ev.BoardLoaded | ev.Problem:
        """The board as the hub works it out, with what waits on this person."""
        try:
            read = reads.board(tasks.board(self.client, room))
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read the board: {_reason(err)}")
        return ev.BoardLoaded(room, read, self._waiting(room))

    def roster(self, room: RoomName) -> ev.RosterLoaded | ev.Problem:
        """Who's in the room, and what each is doing now."""
        try:
            read = roster.roster(
                rooms.members(self.client, room), rooms.presence(self.client, room)
            )
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read who's here: {_reason(err)}")
        return ev.RosterLoaded(room, replace(read, machines=self._machines(room)))

    def _machines(self, room: RoomName) -> Mapping[Handle, Machine]:
        """The room's agents the person's own machines started. Unread, it's
        none: nothing then offers to stop one on its machine, as in the app
        before its machines are read."""
        try:
            listed = agents.listed(self.client, room)
            yours = machines.mine(runners.listed(self.client), here=self.here(), me=self.handle)
        except (HubError, httpx.HTTPError):
            return MappingProxyType({})
        return machines.running(listed, yours)

    def schedules(self, room: RoomName) -> ev.SchedulesLoaded | ev.Problem:
        """The room's schedules, every agent's."""
        try:
            body = schedule_reads.list_schedules(self.client, room)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read the schedules: {_reason(err)}")
        return ev.SchedulesLoaded(room, lists.schedules(body))

    def links(self, room: RoomName) -> ev.LinksLoaded | ev.Problem:
        """What the room's messages linked to and named, from message search."""
        try:
            web = self._all_found(room, "has:link")
            refs = self._all_found(room, "has:ref")
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read the links: {_reason(err)}")
        return ev.LinksLoaded(room, lists.links(web, refs, room))

    def _all_found(self, room: RoomName, query: str) -> list[dict]:
        """Every hit for ``query``, newest first, up to :data:`lists.LINK_MESSAGES`."""
        hits: list[dict] = []
        cursor: str | None = None
        while True:
            page = message_search.search(
                self.client, room, query, limit=lists.LINK_PAGE, cursor=cursor
            )
            hits += [h for h in page.get("hits") or () if isinstance(h, dict)]
            cursor = page.get("next_cursor")
            if not cursor or len(hits) >= lists.LINK_MESSAGES:
                return hits

    def schedule_act(self, room: RoomName, name: str, act: ScheduleAct) -> ev.Problem | None:
        """Do ``act`` to the schedule ``name``, recorded as this person's."""
        try:
            if act is ScheduleAct.RUN:
                schedule_reads.run(self.client, room, name)
            elif act is ScheduleAct.DELETE:
                schedule_reads.delete(self.client, room, name)
            else:
                change = (
                    {"paused": act is ScheduleAct.PAUSE}
                    if act is not ScheduleAct.RENEW
                    else {"renew": True}
                )
                schedule_reads.update(
                    self.client, room, name, {**change, "updated_by": self.handle}
                )
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't {act.value} {name}: {_reason(err)}")
        return None

    def act(
        self, room: RoomName, handle: Handle, act: Act, *, stop_on: Machine | None = None
    ) -> ev.Problem | None:
        """Do ``act`` to ``handle``, as this person; a Problem when the hub
        refuses. Whatever asks first has asked by now (:mod:`..state.controls`).

        Unregistering with ``stop_on`` stops the agent on that machine first,
        as the app does: the stop names the agent, and if it fails the agent
        stays registered, to try again."""
        if stop_on is not None and act is Act.UNREGISTER:
            try:
                runners.stop_agent(self.client, stop_on.id, room, handle)
            except (HubError, httpx.HTTPError) as err:
                why = _reason(err)
                return ev.Problem(
                    f"Couldn't stop @{handle} on {stop_on.name}, so it's still here: {why}"
                )
        try:
            if act is Act.UNREGISTER:
                agents.delete_manifest(self.client, room, f"agents/{handle}")
            elif act is Act.REMOVE:
                rooms.remove_person(self.client, room, handle)
            else:
                agents.control(self.client, room, handle, act.value, by=self.handle)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't {act.value} @{handle}: {_reason(err)}")
        return None

    def waiting(self, room: RoomName) -> ev.WaitingLoaded | None:
        """What waits on this person, read again; None when there's nothing to
        say (no handle, or the hub won't), and the count stays as it was."""
        read = self._waiting(room)
        return None if read is None else ev.WaitingLoaded(room, read)

    def settings(self, room: RoomName) -> ev.SettingsLoaded | None:
        """The room's settings, read again; None when the hub won't say, and
        the chat keeps following the ones it had."""
        try:
            return ev.SettingsLoaded(room, reads.settings(rooms.settings(self.client, room)))
        except (HubError, httpx.HTTPError):
            return None

    def reach(self, room: RoomName, episode: Episode | None) -> Reach | ev.Problem:
        """How many ``@here`` and ``@all`` wake for this person writing in
        ``episode`` (the room's channel without one), as the hub resolves them."""
        try:
            read = rooms.mention_groups(self.client, room, episode=episode, sender=self.handle)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't count who @here and @all reach: {_reason(err)}")
        return Reach(read.here.count, read.all_.count, in_task=episode is not None)

    def skills(self, room: RoomName) -> list[Skill] | ev.Problem:
        """The room's skills, for ``/`` completion, the one updated last first,
        each with the first line of what it's for."""
        try:
            listed = skill_reads.list_skills(self.client, room).skills
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't list the room's skills: {_reason(err)}")
        return [
            Skill(s.name, _first_line(s.description if isinstance(s.description, str) else ""))
            for s in listed
        ]

    def memories(self, room: RoomName) -> list[Listing] | ev.Problem:
        """The room's memories, for the picker, the one written last first."""
        try:
            return pages.listings(memory.summaries(self.client, room))
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't list the room's memories: {_reason(err)}")

    def files(self, room: RoomName) -> list[Upload] | ev.Problem:
        """The files put in the room, for the picker, the newest first."""
        try:
            return pages.uploads(files.list_files(self.client, room))
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't list the room's files: {_reason(err)}")

    def search(self, query: str) -> Found | ev.Problem:
        """Search everything this person can see, best first (``/``)."""
        try:
            answer = search.everything(self.client, query, viewer=self.handle)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't search: {_reason(err)}")
        return reads.found(answer)

    def find(
        self, room: RoomName, query: str, thread: Episode | None = None
    ) -> Matches | ev.Problem:
        """The room's messages that match ``query``, newest first; in
        ``thread``, only that thread's (``ctrl+x /``)."""
        try:
            answer = message_search.search(
                self.client, room, find.scoped(query, thread), limit=FIND_LIMIT
            )
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't find: {_reason(err)}")
        return found.matches(answer, query, room)

    def message(self, room: RoomName, message_id: str) -> Said | None | ev.Problem:
        """One message, to say which thread it's in; None when it's gone."""
        try:
            read = chat.message(self.client, room, message_id)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read that message: {_reason(err)}")
        return None if read is None else reads.said(read, room)

    def page(self, room: RoomName, key: MemoryKey) -> ev.PageLoaded | ev.Problem:
        """One memory and its links. Its links are a second read the page
        does without when it fails: the page is still worth showing."""
        try:
            read = memory.read_memory(self.client, room, key)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't read {key}: {_reason(err)}")
        try:
            linked = memory.links(self.client, room, key)
        except (HubError, httpx.HTTPError):
            linked = None
        return ev.PageLoaded(room, pages.page(read, linked))

    def _waiting(self, room: RoomName) -> tuple[Waiting, ...] | None:
        """``GET /waiting`` for this person; None for a reader with no handle,
        or when the hub won't say: the chat works without it."""
        if self.handle is None:
            return None
        try:
            return reads.waiting(tasks.waiting_on(self.client, room, self.handle))
        except (HubError, httpx.HTTPError):
            return None


def _reason(err: Exception) -> str:
    """Why a call failed, in the words ``mycelium`` uses for it."""
    if isinstance(err, HubError):
        return f"the hub answered {err.status_code}"
    return "the hub isn't answering"


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")
