"""The Industrial Connectivity Hub in the real app: it opens, and nothing secret that is typed there is kept."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

import shoir_connector_guard
from shoir_data_export import build_export
from test_sign_in_and_password import edge, open_app, sign_in  # noqa: F401  (edge is a fixture)

HUB = "Industrial Connectivity Hub"
PASSWORD, TOKEN = "MARK-password", "MARK-token"


SECRET_ADDRESSES = [
    ("SQL", f"postgresql://reader:{PASSWORD}@db.example.com/plant"), ("SQL", f"reader:{PASSWORD}@db.example.com/plant"),
    ("REST", f"https://db.example.com/x?sig={PASSWORD}&token={PASSWORD}"),
]


@pytest.fixture
def hub(edge, monkeypatch):  # noqa: F811
    from industrial_platform import PLATFORM_CATALOG
    from shoir_application_shell import _module_target_section

    monkeypatch.setattr(shoir_connector_guard, "public_address", lambda *_, **__: pytest.fail("a server was contacted"))
    at = sign_in(open_app())
    at.session_state["_shoir_requested_module"] = HUB
    at.session_state["shoir_shell_section"] = _module_target_section(HUB, {item["name"]: item for item in PLATFORM_CATALOG})
    return at.run().run()


@pytest.mark.parametrize("system, address", SECRET_ADDRESSES)
def test_the_hub_opens_in_the_app_and_keeps_no_secret(system, address, hub, edge, tmp_path):  # noqa: F811
    assert not hub.exception, [item.value for item in hub.exception]
    hub.selectbox(key="conn_wizard_system").select(system).run()
    assert hub.selectbox(key=f"conn_wizard_protocol_{system}").value == system
    hub.text_input(key="conn_wizard_endpoint").input(address)
    hub.text_input(key="conn_wizard_secret_ref").input(TOKEN)
    hub.button(key="conn_wizard_test").click().run()
    assert not hub.exception and "Configuration Error" in " ".join(item.value for item in hub.markdown)
    state = hub.session_state._state.filtered_state
    content, manifest = build_export(state["current_user"], state)
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        exported = b"".join(archive.read(name) for name in archive.namelist()).decode()
    stored = json.dumps(edge.state("tenant-a"), default=str) + exported
    stored += "".join(path.read_bytes().decode("latin-1") for path in Path(tmp_path).rglob("*") if path.is_file())
    shown = " ".join(str(item.value) for item in [*hub.markdown, *hub.dataframe, *hub.warning, *hub.caption])
    assert ("db.example.com" in stored or "(address not kept)" in stored) and PASSWORD not in stored + shown and TOKEN not in stored + shown
