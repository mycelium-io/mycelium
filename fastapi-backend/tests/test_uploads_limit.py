# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The largest upload is one number for the hub and the app
(``contracts/uploads.json``): the app checks a file against it before sending,
and its own server passes a body that size through to here. They drifted once,
and an 18 MB image reached the hub cut at 10 MB."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "uploads.json").read_text()
)


def test_the_hub_s_default_cap_is_the_contract_s() -> None:
    assert Settings.model_fields["UPLOADS_MAX_BYTES"].default == CONTRACT["max_bytes"]
