# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the composer's commands send the hub, through the routes the app's
composer uses and the CLI's own request functions: a task through the tasks
route (which mints its thread), a memory through the memory route, an engine
through the engines route, a schedule through the schedules route, and an
agent through its machine's runner (:mod:`..state.commands.plans` says
which, and why a line can't run).

Every call's value comes back with no control character in its text
(:mod:`.clean`), the person's machines included, since their names are
the hub's to say.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from mycelium import agents, chat, memory, runners
from mycelium import schedules as schedule_writes
from mycelium.board import tasks
from mycelium.client import hub_error_detail
from mycelium.exceptions import HubError
from mycelium.tui.data import clean, pages
from mycelium.tui.data import machines as mine
from mycelium.tui.data.blocks import writes
from mycelium.tui.state import events as ev
from mycelium.tui.state.commands.machines import Program, Runner
from mycelium.tui.state.commands.plans import (
    AddEngine,
    FileTask,
    Ran,
    Runnable,
    SaveSchedule,
    Shown,
    StartAgent,
    StartThread,
    WriteMemory,
)
from mycelium.tui.state.model import Episode

if TYPE_CHECKING:
    from collections.abc import Callable

    from mycelium.tui.state.blocks.interactive import FollowUp
    from mycelium.tui.state.model import Handle
    from mycelium_backend_client import Client
    from mycelium_backend_client.models import RunnerRead

#: What a 404 and a 409 are.
_NOT_FOUND, _TAKEN = 404, 409


@clean.scrubbed_calls
class Commands:
    """The person's commands, sent as ``handle``."""

    def __init__(
        self, client: Client, handle: Handle, *, here: Callable[[], str | None] = mine.here
    ) -> None:
        self.client = client
        self.handle = handle
        #: This computer's runner id (:mod:`.machines`).
        self.here = here

    def machines(self) -> list[Runner] | ev.Problem:
        """The person's own connected machines: this computer's and the ones
        they own. Nobody else's is ever listed."""
        try:
            listed = runners.listed(self.client)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't list your machines: {_why(err)}")
        ids = mine.mine(listed, here=self.here(), me=self.handle)
        return [_runner(r) for r in listed if r.id in ids and r.connected]

    def run(self, room: str, plan: Runnable) -> Ran | ev.Problem:
        """Carry out ``plan`` in ``room``."""
        try:
            match plan:
                case FileTask(request, extra):
                    return self._file(room, request, extra)
                case WriteMemory(key, text, seen):
                    return self._write(room, key, text, seen)
                case StartThread(key, title):
                    return self._thread(room, key, title)
                case StartAgent(runner, handle, program, cwd):
                    runners.launch_agent(
                        self.client,
                        runner.id,
                        room=room,
                        handle=handle,
                        framework=program.id,
                        cwd=cwd,
                        created_by=self.handle,
                    )
                    return Ran(f"Asked {runner.name} to start @{handle} with {program.name}.")
                case SaveSchedule(fields, owner, _, _):
                    schedule_writes.create(self.client, room, fields)
                    return Ran(f"Saved {fields['name']}. It wakes @{owner} on its timer.")
                case AddEngine(handle, kind):
                    agents.create_engine(
                        self.client, room, handle=handle, kind=kind, by=self.handle
                    )
                    return Ran(f"Added @{handle}. Mention it to put it to work.")
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't {_doing(plan)}: {_why(err)}")

    def _file(self, room: str, request: dict[str, str], extra: dict) -> Ran:
        task = tasks.create_task(
            self.client,
            room,
            title=request["title"],
            handle=request["handle"],
            assign=request.get("assignee"),
            key=request.get("key"),
        )
        if extra:
            tasks.write_fields(
                self.client, room, {"key": task.key, "handle": self.handle, "fields": extra}
            )
        return Ran(f"Filed {task.key}.")

    def tick(  # noqa: PLR0913 - what a tick is
        self, room: str, key: str, *, read: int, source: str, ticked: bool
    ) -> ev.Problem | None:
        """Tick a check on ``key``'s page, or untick it, at version ``read``."""
        try:
            writes.tick(
                self.client, room, key, read=read, source=source, by=self.handle, ticked=ticked
            )
        except writes.Moved:
            return ev.Problem(f"{key} changed since you read it. Look again, then tick it.")
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't tick it: {_why(err)}")
        return None

    def file_follow_up(
        self, room: str, key: str, *, read: int, follow_up: FollowUp
    ) -> str | ev.Problem:
        """File a follow-up on ``key``'s page as a task: the task's key."""
        try:
            return writes.file(
                self.client, room, key, read=read, follow_up=follow_up, by=self.handle
            )
        except writes.Moved:
            return ev.Problem(f"{key} changed since you read it. Look again, then file it.")
        except writes.AlreadyFiled as filed:
            return ev.Problem(f"It's filed already, as {filed.key}.")
        except writes.NotMarked as unmarked:
            why = "the page changed" if unmarked.moved else _why(unmarked.cause)
            return ev.Problem(
                f"Filed as {unmarked.task}, but {why}, so it isn't marked filed yet. "
                "Don't file it again."
            )
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't file it: {_why(err)}")

    def thread_from(self, room: str, message: str) -> Episode | ev.Problem:
        """Start a thread from a message in the room's channel, named by the
        hub after its first line, as the app's "Start a thread" does."""
        try:
            made = chat.thread_from(self.client, room, message, self.handle)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't start the thread: {_why(err)}")
        if not isinstance(made.episode, str) or not made.episode:
            return ev.Problem("Couldn't start the thread: the hub didn't say where it is.")
        return Episode(made.episode)

    def task_from(self, room: str, title: str, body: str) -> Episode | None | ev.Problem:
        """File a task made from a message, as the app's "Make a task" does:
        its thread to open, None if the hub gave it none."""
        try:
            task = tasks.create_task(self.client, room, title=title, handle=self.handle, body=body)
        except (HubError, httpx.HTTPError) as err:
            return ev.Problem(f"Couldn't make the task: {_why(err)}")
        return Episode(task.episode) if isinstance(task.episode, str) and task.episode else None

    def shown(self, room: str, key: str) -> Shown | ev.Problem:
        """The page at ``key`` as the editor opens on it, read once, so what's
        saved replaces only this version (0 for a page not there yet). A
        page that holds structured data isn't text to edit."""
        try:
            page = memory.read_memory(self.client, room, key)
        except HubError as err:
            if err.status_code == _NOT_FOUND:
                return Shown("", 0)
            return ev.Problem(f"Couldn't open {key}: {_why(err)}")
        except httpx.HTTPError as err:
            return ev.Problem(f"Couldn't open {key}: {_why(err)}")
        if not isinstance(page.value, str):
            return ev.Problem(
                f"{key} holds structured data, so it isn't opened as text here. "
                f"Change it with mycelium memory set {key}."
            )
        return Shown(pages.text_of(page), page.version)

    def version(self, room: str, key: str) -> int | None | ev.Problem:
        """The version at ``key`` now; None for a page not there."""
        try:
            return memory.read_memory(self.client, room, key).version
        except HubError as err:
            if err.status_code == _NOT_FOUND:
                return None
            return ev.Problem(f"Couldn't save {key}: {_why(err)}")
        except httpx.HTTPError as err:
            return ev.Problem(f"Couldn't save {key}: {_why(err)}")

    def _write(self, room: str, key: str, text: str, seen: int | None) -> Ran | ev.Problem:
        """Write ``text`` at ``key``, replacing only the version ``seen``:
        a page changed since is refused (409), not overwritten."""
        try:
            memory.save_memory(self.client, room, _item(key, text, self.handle, seen))
        except HubError as err:
            if err.status_code == _TAKEN and seen is not None:
                return ev.Problem(f"{key} changed since you saw it, so this wasn't saved.")
            raise
        return Ran(f"Updated {key}." if seen else f"Saved {key}.")

    def _thread(self, room: str, key: str, title: str) -> Ran:
        """A ``context/`` page with the title as its heading, made only if
        it isn't there: version 0 makes the hub refuse (409) a key that
        exists, so one made a moment ago elsewhere is opened, not replaced."""
        try:
            memory.save_memory(self.client, room, _item(key, f"# {title}", self.handle, 0))
        except HubError as err:
            if err.status_code != _TAKEN:
                raise
            return Ran(f"Opened {key}, which was already there.", opens=key)
        return Ran(f"Started {key}.", opens=key)


def _item(key: str, text: str, by: str, version: int | None) -> object:
    """A memory write as the app's composer sends it: the text as both its
    value and its searchable text."""
    from mycelium_backend_client.models import MemoryCreate

    item = MemoryCreate(key=key, value=text, content_text=text, created_by=by)
    if version is not None:
        item.base_version = version
    return item


def _runner(read: RunnerRead) -> Runner:
    def given[T](value: object, kind: type[T], default: T) -> T:
        return value if isinstance(value, kind) else default

    programs = tuple(
        Program(
            f.id, f.name, given(f.version, str, ""), launchable=given(f.launchable, bool, False)
        )
        for f in given(read.frameworks, list, [])
    )
    return Runner(
        read.id,
        read.label,
        host=given(read.host, str, "herdr"),
        herdr=given(read.herdr, bool, False),
        roots=tuple(given(read.roots, list, [])),
        programs=programs,
    )


def _doing(plan: Runnable) -> str:
    match plan:
        case FileTask():
            return "file the task"
        case WriteMemory(key):
            return f"save {key}"
        case StartThread(key):
            return f"start {key}"
        case StartAgent(runner, handle):
            return f"ask {runner.name} to start @{handle}"
        case SaveSchedule(fields):
            return f"save {fields['name']}"
        case AddEngine(handle):
            return f"add @{handle}"


def _why(err: Exception) -> str:
    """Why the hub refused, in its own words when it gave some."""
    if isinstance(err, HubError):
        said = hub_error_detail(err.content)
        return said or f"the hub answered {err.status_code}"
    return "the hub isn't answering"
