"""The zones page's side in Home Assistant, and how full the recording space is."""

from __future__ import annotations

from pathlib import Path
import re

import httpx2
import pytest

from custom_components.cloud_cam import zones
from custom_components.cloud_cam.api import CloudCamClient, CloudCamResponseError
from custom_components.cloud_cam.zones import zones_from_lists


def client_for(handler) -> CloudCamClient:
    """Return a client whose requests are answered by the handler."""
    return CloudCamClient(
        httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        "192.0.2.10",
        8555,
        "user",
        "made-up",
    )


def test_drawn_zones_are_taken_as_typed_ones_are() -> None:
    assert zones_from_lists([], 4) == ()
    assert zones_from_lists([[0, 0, 100, 25], [60, 50, 40, 50]], 4) == (
        (0, 0, 100, 25),
        (60, 50, 40, 50),
    )
    assert zones_from_lists([[99, 99, 1, 1]], 1) == ((99, 99, 1, 1),)


@pytest.mark.parametrize(
    "value",
    [
        None,
        "0,0,100,25",
        {"zones": []},
        [[0, 0, 100]],
        [[0, 0, 100, 25, 1]],
        [[0, 0, 0, 10]],
        [[0, 0, 10, 0]],
        [[50, 0, 51, 10]],
        [[0, 95, 10, 6]],
        [[-1, 0, 5, 5]],
        [[0.5, 0, 5, 5]],
        [[0.0, 0, 5, 5]],
        [["0", "0", "5", "5"]],
        [[True, 0, 5, 5]],
        ["0,0,5,5"],
        [[0, 0, 5, 5], None],
    ],
)
def test_other_things_are_refused(value) -> None:
    with pytest.raises(ValueError):
        zones_from_lists(value, 4)


def test_no_more_zones_than_the_camera_takes() -> None:
    four = [[0, 0, 10, 10], [10, 10, 10, 10], [20, 20, 10, 10], [30, 30, 10, 10]]
    assert len(zones_from_lists(four, 4)) == 4
    with pytest.raises(ValueError):
        zones_from_lists(four, 3)
    with pytest.raises(ValueError):
        zones_from_lists([[0, 0, 10, 10]], 0)


def test_the_page_is_where_the_dialog_points() -> None:
    assert zones.zones_editor_path("entry") == "/cloud-cam-zones/entry"


def test_the_script_is_there_and_names_what_home_assistant_is_told() -> None:
    """The element, the address and the commands are the same on both sides."""
    script = (
        Path(zones.__file__).parent / zones.STATIC_DIR / zones.PANEL_FILE
    ).read_text(encoding="utf-8")
    assert f'customElements.define("{zones.PANEL_ELEMENT}"' in script
    assert f'"/{zones.PANEL_URL_PATH}"' in script
    commands = set(re.findall(r'"(cloud_cam/zones/[a-z]+)"', script))
    assert commands == {zones.WS_CAMERAS, zones.WS_GET, zones.WS_PICTURE, zones.WS_SET}
    # nothing is fetched from anywhere else
    assert "http://" not in script and "https://" not in script


async def test_how_much_is_recorded() -> None:
    listing = {
        "clips": [
            {"name": "1796000000-360-12000", "bytes": 1_500_000},
            {"name": "1796000100-30-1000", "bytes": 100_000},
        ],
        "used": 1_600_000,
        "space": 200,
        "record": True,
    }
    client = client_for(lambda request: httpx2.Response(200, json=listing))
    recording = await client.get_recording()
    assert (recording.clips, recording.used) == (2, 1_600_000)


async def test_a_listing_without_its_sum_is_refused() -> None:
    client = client_for(lambda request: httpx2.Response(200, json={"clips": []}))
    with pytest.raises(CloudCamResponseError):
        await client.get_recording()
