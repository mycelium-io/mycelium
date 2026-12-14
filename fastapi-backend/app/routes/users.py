# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
User + team endpoints — the human as a first-class principal.

The user store is global (people span rooms), unlike the room-scoped agent
manifests. Owner/team on a manifest point here; these endpoints surface the
records and the per-user / per-team owned-agent roll-ups. Self-asserted:
handles are consistent, not cryptographic.

GET  /users            — list users, each with an owned-agent roll-up
POST /users            — create/upsert a user record
GET  /users/{handle}   — one user + the agents they own
GET  /users/{handle}/room-folders — how they organize their rooms list
PUT  /users/{handle}/room-folders — replace it
GET  /users/{handle}/settings — their settings that follow them across UIs
PATCH /users/{handle}/settings — change some of them
GET  /teams            — teams rolled up from manifests + user memberships
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request

from app.schemas import (
    PersonalSetting,
    PersonalSettingsRead,
    RoomFolders,
    TeamListResponse,
    TeamRead,
    UserCreate,
    UserListResponse,
    UserRead,
    refusals,
)
from app.services import actor, personal_settings, principals, room_folders

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])


@router.get("/users", response_model=UserListResponse)
async def list_users():
    """List every registered user with their owned-agent roll-up."""
    users = [UserRead(**u) for u in principals.list_users_with_rollup()]
    return UserListResponse(users=users, total=len(users))


@router.post("/users", response_model=UserRead, status_code=201, responses=refusals(500))
async def create_user(payload: UserCreate):
    """Create or upsert a user in the global store."""
    principals.write_user(payload.model_dump())
    user = principals.user_with_rollup(payload.handle)
    if user is None:  # pragma: no cover — just written
        raise HTTPException(status_code=500, detail="user write did not persist")
    return UserRead(**user)


@router.get("/users/{handle}", response_model=UserRead, responses=refusals(404))
async def get_user(handle: str):
    """One user record plus the agents they own."""
    user = principals.user_with_rollup(handle)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return UserRead(**user)


def _own_handle(request: Request, handle: str) -> str:
    """The handle whose folders these are. On a gated hub, only your own: a
    person's layout is theirs to read and write, like their queue."""
    return actor.bind_actor(request, handle, field="handle")


@router.get("/users/{handle}/room-folders", response_model=RoomFolders, responses=refusals(403))
async def get_room_folders(handle: str, request: Request) -> RoomFolders:
    """How this person has organized their rooms list. None yet reads as empty."""
    return room_folders.load(_own_handle(request, handle))


@router.put(
    "/users/{handle}/room-folders", response_model=RoomFolders, responses=refusals(403, 422)
)
async def put_room_folders(handle: str, payload: RoomFolders, request: Request) -> RoomFolders:
    """Replace this person's folders with ``payload`` (the whole layout)."""
    try:
        return room_folders.save(_own_handle(request, handle), payload)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err


def _settings_read(values: dict[str, Any]) -> PersonalSettingsRead:
    return PersonalSettingsRead(
        values=values,
        settings=[PersonalSetting(**s) for s in personal_settings.described(values)],
    )


@router.get(
    "/users/{handle}/settings", response_model=PersonalSettingsRead, responses=refusals(403)
)
async def get_personal_settings(handle: str, request: Request) -> PersonalSettingsRead:
    """This person's settings that follow them, each one's default filled in."""
    return _settings_read(personal_settings.read(_own_handle(request, handle)))


@router.patch(
    "/users/{handle}/settings", response_model=PersonalSettingsRead, responses=refusals(403, 422)
)
async def patch_personal_settings(
    handle: str, request: Request, changes: Annotated[dict[str, Any], Body()]
) -> PersonalSettingsRead:
    """Change some of this person's settings: a map of setting ids to values, a
    null putting one back to its default. Checked whole before anything is saved."""
    try:
        return _settings_read(personal_settings.change(_own_handle(request, handle), changes))
    except personal_settings.SettingRefused as err:
        raise HTTPException(status_code=422, detail=str(err)) from err


@router.get("/teams", response_model=TeamListResponse)
async def list_teams():
    """Teams rolled up from agent manifests and user memberships."""
    teams = [TeamRead(**t) for t in principals.list_teams()]
    return TeamListResponse(teams=teams, total=len(teams))
