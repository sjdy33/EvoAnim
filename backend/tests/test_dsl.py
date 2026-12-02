import pytest

from evoanim.config import ROOT, read_json
from evoanim.validator import validate_scene


@pytest.fixture
def scene():
    return read_json(ROOT / "tasks/pelican_bicycle.scene.json")


def test_fixture_round_trips(scene):
    assert validate_scene(scene).dsl() == scene


@pytest.mark.parametrize("case", ["asset", "parameter", "time", "code", "cycle", "part"])
def test_rejects_invalid_scene(scene, case):
    if case == "asset":
        scene["entities"][0]["asset_ref"] = "file://evil.svg"
    elif case == "parameter":
        scene["motions"][1]["radius"] = 0
    elif case == "time":
        scene["motions"][0]["end"] = 192
    elif case == "code":
        scene["motions"][0]["script"] = "python()"
    elif case == "cycle":
        scene["constraints"].append({
            "type": "attach", "source": {"entity": "bike", "anchor": "seat"},
            "destination": {"entity": "rider", "anchor": "pelvis"},
        })
    else:
        scene["motions"][0]["target"]["part"] = "missing"
    with pytest.raises(ValueError):
        validate_scene(scene)
