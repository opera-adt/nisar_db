"""Whole-archive searches keep only what a product reads (no network).

The viewer's ``nisar-db search`` over every GSLC held ~227,000 full UMM-G
records (~31 kB of JSON each) and passed 24 GB, past a 16 GB CI runner.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import re
from pathlib import Path

import pytest

from nisar_db.search.cmr import (
    _JSON_SEARCH_URL,
    fetch_cmr_pages,
    fetch_umm_granules,
    slim_umm_item,
)
from nisar_db.search.models import NISARProduct, UrlType

# Two real records from CMR: a validated GSLC and a validated GUNW.
RECORDS = json.loads(
    (Path(__file__).parent / "data" / "cmr_umm_validated.json").read_text()
)
NAMES = [f"NISAR_L2_PR_GSLC_{i:03d}" for i in range(7)]


def _fields(product: NISARProduct) -> dict:
    return {k: v for k, v in dataclasses.asdict(product).items() if k != "metadata"}


@pytest.mark.parametrize("record", RECORDS, ids=["gslc", "gunw"])
@pytest.mark.parametrize("url_type", [UrlType.HTTPS, UrlType.S3])
def test_a_slim_record_gives_the_same_product(record: dict, url_type: UrlType) -> None:
    full = NISARProduct.from_cmr_item(record, url_type=url_type)
    slim = NISARProduct.from_cmr_item(slim_umm_item(record), url_type=url_type)

    assert _fields(slim) == _fields(full)
    assert full.crid == "P05036"


@pytest.mark.parametrize("record", RECORDS, ids=["gslc", "gunw"])
def test_a_slim_record_is_a_fraction_of_the_full_one(record: dict) -> None:
    slim = slim_umm_item(record)

    assert len(json.dumps(slim)) < len(json.dumps(record)) / 8
    assert len(slim["umm"]["RelatedUrls"]) <= 4


def test_the_parser_reads_no_attribute_the_slim_record_drops() -> None:
    source = inspect.getsource(NISARProduct.extract_attributes_from_metadata)
    compared = set(re.findall(r'name == "([A-Z_]+)"', source))

    assert compared == set(NISARProduct.ATTRIBUTE_NAMES)


@pytest.mark.parametrize("record", RECORDS, ids=["gslc", "gunw"])
def test_the_cmr_flags_survive(record: dict) -> None:
    # catalog_flags (scripts/collect_granule_qa.py) reads these three.
    def flags(item: dict) -> dict:
        wanted = {"JOINT_OBSERVATION", "FULL_FRAME", "ORBIT_TYPE"}
        return {
            a["Name"]: a["Values"]
            for a in item["umm"]["AdditionalAttributes"]
            if a["Name"] in wanted
        }

    assert len(flags(record)) == 3
    assert flags(slim_umm_item(record)) == flags(record)


@pytest.mark.parametrize("record", RECORDS, ids=["gslc", "gunw"])
def test_only_the_crid_identifier_is_kept(record: dict) -> None:
    (crid,) = slim_umm_item(record)["umm"]["DataGranule"]["Identifiers"]

    assert crid == {"Identifier": "P05036", "IdentifierType": "CRID"}


def test_pages_are_slimmed_as_they_arrive(fake_cmr) -> None:
    fake_cmr(NAMES)

    # Three pages: the first, and two from the sequential walk.
    items = fetch_cmr_pages(
        _JSON_SEARCH_URL,
        {"page_size": 3},
        max_workers=1,
        slim=lambda entry: {"id": entry["id"]},
    )

    assert len(items) == len(NAMES)
    assert all(set(item) == {"id"} for item in items)


def test_fetch_umm_granules_returns_slim_records(fake_cmr) -> None:
    fake_cmr(NAMES, hidden={"G0003-ASF"})

    items = fetch_umm_granules({"page_size": 2000}, max_workers=1)

    # The recovered record is slimmed like the rest.
    assert sorted(item["umm"]["GranuleUR"] for item in items) == NAMES
    assert all(set(item["meta"]) == {"concept-id"} for item in items)
