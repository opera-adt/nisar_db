"""The catalog builds keep only the links a catalog row stores (no network).

The daily GSLC catalog build held every atom-JSON entry with all its links
(~38 kB each in memory) for ~227,000 granules and peaked at 12.4 GB of a
16 GB CI runner.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from nisar_db.catalog import create_gslc_catalog, create_gunw_catalog
from nisar_db.catalog._common import extract_urls, pick_links, slim_catalog_entry
from nisar_db.search.cmr import search_nisar_granules

# Two real atom-JSON entries from CMR: a validated GSLC and a validated GUNW.
ENTRIES = json.loads(
    (Path(__file__).parent / "data" / "cmr_atom_validated.json").read_text()
)
NAMES = [f"NISAR_L2_PR_GSLC_{i:03d}" for i in range(7)]


@pytest.mark.parametrize("entry", ENTRIES, ids=["gslc", "gunw"])
def test_a_slim_entry_gives_the_same_urls(entry: dict) -> None:
    urls = extract_urls(entry["links"])

    assert extract_urls(slim_catalog_entry(entry)["links"]) == urls
    assert set(urls) == {"url", "s3_url", "browse_url", "metadata_url"}


@pytest.mark.parametrize("entry", ENTRIES, ids=["gslc", "gunw"])
def test_a_slim_entry_is_a_fraction_of_the_full_one(entry: dict) -> None:
    slim = slim_catalog_entry(entry)

    assert (slim["id"], slim["title"]) == (entry["id"], entry["title"])
    assert len(slim["links"]) == 4
    assert len(json.dumps(slim)) < len(json.dumps(entry)) / 8


def test_the_first_link_of_each_kind_wins() -> None:
    data = "http://esipfed.org/ns/fedsearch/1.1/data#"
    links = [
        {"rel": data, "href": "https://asf/g.h5"},
        # A collection-level search page that reuses the rel.
        {"rel": data, "href": "https://search.asf/"},
    ]

    assert pick_links(links) == {"url": links[0]}


def test_search_nisar_granules_slims_each_entry(fake_cmr) -> None:
    fake_cmr(NAMES)

    df = search_nisar_granules(
        "NISAR_L2_GSLC_V1", max_workers=1, slim=lambda e: {**e, "title": "x"}
    )

    assert list(df["name"]) == ["x"] * len(NAMES)


@pytest.mark.parametrize(
    ("module", "search"),
    [
        (create_gslc_catalog, "search_gslc_products"),
        (create_gunw_catalog, "search_gunw_products"),
    ],
)
def test_catalog_builds_slim_their_search(
    monkeypatch: pytest.MonkeyPatch, module: Any, search: str
) -> None:
    seen: dict[str, Any] = {}

    def fake_search(**kwargs: Any) -> pd.DataFrame:
        seen.update(kwargs)
        return pd.DataFrame()

    monkeypatch.setattr(module, "search_nisar_granules", fake_search)
    getattr(module, search)()

    assert seen["slim"] is slim_catalog_entry
