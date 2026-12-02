import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_asset_ids_hierarchy_pivots_and_previews():
    runpy.run_path(str(ROOT / "scripts/build_assets.py"))["build"](check=True)
