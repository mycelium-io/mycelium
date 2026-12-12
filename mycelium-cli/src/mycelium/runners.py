# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the hub knows about a runner and the jobs it was sent.

``mycelium runner status`` and the agent controls read these. The runner's
own side of the conversation (hello, the job long-poll, reports) lives in
``mycelium.runner.daemon``. A refusal raises :class:`~mycelium.exceptions.HubError`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mycelium_backend_client import Client
    from mycelium_backend_client.models import RunnerJobRead, RunnerRead


def read(client: Client, runner_id: str) -> RunnerRead:
    """One runner as the hub last heard from it. A runner the hub never heard
    from, or one the caller doesn't own, is a 404."""
    from mycelium.client import answered
    from mycelium_backend_client.api.runners import get_runner_api_runners_runner_id_get
    from mycelium_backend_client.models import RunnerRead

    resp = get_runner_api_runners_runner_id_get.sync_detailed(runner_id, client=client)
    return answered(resp, RunnerRead)


def job(client: Client, runner_id: str, job_id: str) -> RunnerJobRead:
    """One job sent to a runner, with its status and what it reported."""
    from mycelium.client import answered
    from mycelium_backend_client.api.runners import (
        get_job_api_runners_runner_id_jobs_job_id_get as job_api,
    )
    from mycelium_backend_client.models import RunnerJobRead

    return answered(job_api.sync_detailed(runner_id, job_id, client=client), RunnerJobRead)


def listed(client: Client) -> list[RunnerRead]:
    """The runners the hub has heard from recently. A verified caller gets only
    its own; on an open hub this is every machine, so a caller narrows it to the
    person's (:func:`mycelium.tui.data.machines.mine`)."""
    from mycelium.client import answered
    from mycelium_backend_client.api.runners import list_runners_api_runners_get

    return answered(list_runners_api_runners_get.sync_detailed(client=client), list)


def launch_agent(
    client: Client,
    runner_id: str,
    *,
    room: str,
    handle: str,
    framework: str,
    cwd: str | None,
    created_by: str,
) -> RunnerJobRead:
    """Ask a runner to start an agent program as ``handle`` in ``room``,
    working in ``cwd`` (its first folder when None). The runner asks on its
    machine before it does, unless it trusts this hub. One that isn't
    connected is a 422."""
    from mycelium.client import answered
    from mycelium_backend_client.api.runners import (
        launch_agent_api_runners_runner_id_agents_post as launch_api,
    )
    from mycelium_backend_client.models import RunnerAgentLaunch, RunnerJobRead

    body = RunnerAgentLaunch(
        room=room, handle=handle, framework=framework, cwd=cwd, created_by=created_by
    )
    return answered(launch_api.sync_detailed(runner_id, client=client, body=body), RunnerJobRead)


def stop_agent(client: Client, runner_id: str, room: str, handle: str) -> RunnerJobRead:
    """Ask the runner that started ``handle`` to stop it. The agent stays
    defined in the room. A runner that isn't running it is a 404, and one
    that isn't connected a 422."""
    from mycelium.client import answered
    from mycelium_backend_client.api.runners import (
        stop_agent_api_runners_runner_id_agents_room_name_handle_stop_post as stop_api,
    )
    from mycelium_backend_client.models import RunnerJobRead

    resp = stop_api.sync_detailed(runner_id, room, handle, client=client)
    return answered(resp, RunnerJobRead)
