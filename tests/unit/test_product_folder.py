"""Where ASF keeps PROVISIONAL and VALIDATED granules' files (no network)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from nisar_db.api.browse import browse_url
from nisar_db.filenames import is_validated, product_folder

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"

# Real names, one per collection, as CMR lists them.
GSLC_PROVISIONAL = (
    "NISAR_L2_PR_GSLC_005_113_D_065_2005_QPDH_A_20251118T010538"
    "_20251118T010600_P05012_N_P_J_001"
)
GSLC_VALIDATED = (
    "NISAR_L2_PR_GSLC_001_062_A_019_2005_DHDH_A_20250927T114508"
    "_20250927T114542_P05036_P_F_J_001"
)
GUNW_PROVISIONAL = (
    "NISAR_L2_PR_GUNW_021_013_D_070_022_4000_SH_20260522T024004"
    "_20260522T024039_20260603T024004_20260603T024039_P05023_N_F_J_001"
)
GUNW_VALIDATED = (
    "NISAR_L2_PR_GUNW_036_099_D_071_037_4000_SH_20261124T015038"
    "_20261124T015113_20261206T015039_20261206T015114_P05036_N_F_J_001"
)
# PROVISIONAL also holds a few non-production CRIDs that sort after "P05036".
GSLC_PROVISIONAL_X = (
    "NISAR_L2_PR_GSLC_006_098_A_016_4005_DHDH_A_20251128T233919"
    "_20251128T233954_X05026_N_F_J_001"
)
EXPECTED = {
    GSLC_PROVISIONAL: "NISAR_L2_GSLC_PROVISIONAL_V1",
    GSLC_PROVISIONAL_X: "NISAR_L2_GSLC_PROVISIONAL_V1",
    GSLC_VALIDATED: "NISAR_L2_GSLC_V1",
    GUNW_PROVISIONAL: "NISAR_L2_GUNW_PROVISIONAL_V1",
    GUNW_VALIDATED: "L2_L_GUNW",
}


@pytest.mark.parametrize(("gid", "folder"), EXPECTED.items())
def test_product_folder(gid: str, folder: str) -> None:
    assert product_folder(gid) == folder


def test_validated_is_read_from_the_crid() -> None:
    assert is_validated(GUNW_VALIDATED)
    assert not is_validated(GUNW_PROVISIONAL)
    # A later reprocessing is still validated.
    assert is_validated(GSLC_VALIDATED.replace("P05036", "P05040"))


def test_browse_url_uses_the_granules_folder() -> None:
    assert browse_url(GUNW_VALIDATED) == (
        "https://nisar.asf.earthdatacloud.nasa.gov/BROWSE/L2_L_GUNW/"
        f"{GUNW_VALIDATED}/{GUNW_VALIDATED}_LATLON.png"
    )


def test_script_urls_use_the_granules_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(SCRIPTS))
    for name in ("collect_granule_flags", "collect_granule_qa"):
        sys.modules.pop(name, None)
    import collect_granule_flags
    import collect_granule_qa

    gid = GSLC_VALIDATED
    assert collect_granule_flags.product_url(gid) == (
        f"https://nisar.asf.earthdatacloud.nasa.gov/NISAR/NISAR_L2_GSLC_V1/{gid}/{gid}.h5"
    )
    assert collect_granule_qa.qa_url(gid).endswith(
        f"/NISAR/NISAR_L2_GSLC_V1/{gid}/{gid}_QA_STATS.h5"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_viewer_js_agrees_with_python() -> None:
    sys.path.insert(0, str(SCRIPTS))
    try:
        import generate_scope_viewer
    finally:
        sys.path.remove(str(SCRIPTS))
    js = str(generate_scope_viewer.APP_JS)
    consts = re.search(
        r"  const PRODUCT_FOLDER = .*?const VALIDATED_FIRST_CRID = [^\n]*\n", js, re.S
    )
    func = re.search(r"\n  function productFolder\(.*?\n  \}\n", js, re.S)
    assert consts and func
    source = (
        consts.group(0)
        + func.group(0)
        + f"console.log(JSON.stringify({json.dumps(list(EXPECTED))}"
        + ".map(productFolder)));\n"
    )
    node = shutil.which("node")
    assert node is not None
    out = subprocess.run(
        [node, "-e", source], capture_output=True, text=True, check=True
    )
    assert json.loads(out.stdout) == list(EXPECTED.values())
