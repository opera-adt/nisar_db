"""Which CMR collections the searches query by default (no network)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from nisar_db.catalog import create_gslc_catalog, create_gunw_catalog
from nisar_db.duplicates import duplicate_groups
from nisar_db.filenames import NISARCollection
from nisar_db.search import cmr


@pytest.mark.parametrize(
    ("product_type", "expected"),
    [
        ("GSLC", ["NISAR_L2_GSLC_PROVISIONAL_V1", "NISAR_L2_GSLC_V1"]),
        ("GUNW", ["NISAR_L2_GUNW_PROVISIONAL_V1", "NISAR_L2_GUNW_V1"]),
    ],
)
def test_product_search_defaults_to_provisional_and_validated(
    monkeypatch: pytest.MonkeyPatch, product_type: str, expected: list[str]
) -> None:
    seen: dict[str, Any] = {}

    def fake_fetch(params: dict[str, Any], **_: Any) -> list:
        seen.update(params)
        return []

    monkeypatch.setattr(cmr, "fetch_umm_granules", fake_fetch)
    cmr.search_nisar_products(product_type=product_type)

    assert seen["short_name"] == expected


def test_an_explicit_short_name_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(
        cmr, "fetch_umm_granules", lambda params, **_: seen.update(params) or []
    )
    cmr.search_nisar_products(short_name="NISAR_L2_GSLC_BETA_V1")

    assert seen["short_name"] == "NISAR_L2_GSLC_BETA_V1"


@pytest.mark.parametrize(
    ("module", "search", "expected"),
    [
        (
            create_gslc_catalog,
            "search_gslc_products",
            NISARCollection.GSLC_SEARCH_SHORT_NAMES,
        ),
        (
            create_gunw_catalog,
            "search_gunw_products",
            NISARCollection.GUNW_SEARCH_SHORT_NAMES,
        ),
    ],
)
def test_catalog_builds_search_provisional_and_validated(
    monkeypatch: pytest.MonkeyPatch, module: Any, search: str, expected: tuple
) -> None:
    seen: dict[str, Any] = {}

    def fake_search(**kwargs: Any) -> pd.DataFrame:
        seen.update(kwargs)
        return pd.DataFrame()

    monkeypatch.setattr(module, "search_nisar_granules", fake_search)
    getattr(module, search)()

    assert seen["short_name"] == list(expected)


def test_validated_reprocessing_wins_over_provisional() -> None:
    # The same acquisition from both collections: Provisional is P05023,
    # Validated P05036. The catalog must keep the Validated one.
    provisional = (
        "NISAR_L2_PR_GSLC_005_113_D_065_2005_QPDH_A_20251118T010538"
        "_20251118T010600_P05023_N_P_J_001"
    )
    validated = provisional.replace("P05023", "P05036")

    common = {"date": "2025-11-18", "mode": "2005", "cov": "F", "pol": "QP"}
    (dup,) = duplicate_groups(
        [{"gid": provisional, **common}, {"gid": validated, **common}], "gslc"
    )

    assert dup["reason"] == "reprocessed"
    assert dup["keep"] == validated
