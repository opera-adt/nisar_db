from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import ClassVar

import pandas as pd

from .utils import _DATE_FMT, _DT_FMT, parts_str

# NISAR TRACK_FRAME_DB
NISAR_DB_GRANULE_ID = "G3817504902-ASF"


# NISAR CMR Collection IDs and short names
class NISARCollection:
    """Collection names and IDs for NISAR products in CMR."""

    # GSLC Collections
    GSLC_BETA_V1_SHORT_NAME = "NISAR_L2_GSLC_BETA_V1"  # Current GSLC short name
    GSLC_PROVISIONAL_V1_SHORT_NAME = "NISAR_L2_GSLC_PROVISIONAL_V1"
    GSLC_VALIDATED_V1_SHORT_NAME = "NISAR_L2_GSLC_V1"  # C3622244601-ASF
    GSLC_PR_SHORT_NAME = "NISAR_L2_PR_GSLC"  # Original/alternative GSLC short name

    # GUNW Collections
    GUNW_BETA_V1_SHORT_NAME = (
        "NISAR_L2_GUNW_BETA_V1"  # Current GUNW short name (if available)
    )
    GUNW_PROVISIONAL_V1_SHORT_NAME = "NISAR_L2_GUNW_PROVISIONAL_V1"
    GUNW_VALIDATED_V1_SHORT_NAME = "NISAR_L2_GUNW_V1"  # C3622247503-ASF
    GUNW_PR_SHORT_NAME = "NISAR_L2_PR_GUNW"  # Original/alternative GUNW short name

    # Every collection per product type. CMR ORs multiple ``short_name``
    # values, so passing a whole tuple spans its collections in one search.
    # GSLC_PROVISIONAL_V1 is concept-id C2854332392-ASF.
    GSLC_SHORT_NAMES = (
        GSLC_BETA_V1_SHORT_NAME,
        GSLC_PROVISIONAL_V1_SHORT_NAME,
        GSLC_VALIDATED_V1_SHORT_NAME,
    )
    GUNW_SHORT_NAMES = (
        GUNW_BETA_V1_SHORT_NAME,
        GUNW_PROVISIONAL_V1_SHORT_NAME,
        GUNW_VALIDATED_V1_SHORT_NAME,
    )

    # What searches use by default. Validated (CRID P05036 on) reprocesses the
    # mission from 2025-09-27, so a frame/date can appear in both collections;
    # ``duplicates.duplicate_groups`` keeps the newest CRID.
    GSLC_SEARCH_SHORT_NAMES = (
        GSLC_PROVISIONAL_V1_SHORT_NAME,
        GSLC_VALIDATED_V1_SHORT_NAME,
    )
    GUNW_SEARCH_SHORT_NAMES = (
        GUNW_PROVISIONAL_V1_SHORT_NAME,
        GUNW_VALIDATED_V1_SHORT_NAME,
    )

    # Provider
    DEFAULT_PROVIDER = (
        "ASF"  # Alaska Satellite Facility is the primary NISAR data provider
    )


#: First CRID of the VALIDATED collections; every PROVISIONAL granule is older.
#: Only production (``P``) CRIDs compare: PROVISIONAL also holds a few ``X``
#: CRIDs (e.g. ``X05026``), which sort after every ``P`` one.
VALIDATED_FIRST_CRID = "P05036"
_CRID_PART = {"GSLC": 13, "GUNW": 15}

# ASF's folder for each product's files (``.../NISAR/<folder>/<gid>/`` and
# ``.../BROWSE/<folder>/<gid>/``). PROVISIONAL and validated GSLC use the
# collection short name; validated GUNW does not.
_FOLDERS = {
    ("GSLC", False): NISARCollection.GSLC_PROVISIONAL_V1_SHORT_NAME,
    ("GSLC", True): NISARCollection.GSLC_VALIDATED_V1_SHORT_NAME,
    ("GUNW", False): NISARCollection.GUNW_PROVISIONAL_V1_SHORT_NAME,
    ("GUNW", True): "L2_L_GUNW",
}


def is_validated(gid: str) -> bool:
    """Return whether a GSLC or GUNW granule is from a VALIDATED collection.

    The granule name carries no maturity label, so it is read from the CRID.

    >>> is_validated("NISAR_L2_PR_GSLC_001_062_A_019_2005_DHDH_A_20250927T114508"
    ...              "_20250927T114542_P05036_P_F_J_001")
    True
    """
    parts = gid.split("_")
    crid = parts[_CRID_PART[parts[3]]]
    return crid[0] == VALIDATED_FIRST_CRID[0] and crid >= VALIDATED_FIRST_CRID


def product_folder(gid: str) -> str:
    """Return the folder ASF keeps a GSLC or GUNW granule's files in.

    >>> product_folder("NISAR_L2_PR_GUNW_036_099_D_071_037_4000_SH_20261124T015038"
    ...                "_20261124T015113_20261206T015039_20261206T015114"
    ...                "_P05036_N_F_J_001")
    'L2_L_GUNW'
    """
    return _FOLDERS[(gid.split("_")[3], is_validated(gid))]


@dataclass(frozen=True)
class GSLCFilename:
    """Parsed fields of a NISAR GSLC granule name."""

    mission: str
    instrument: str
    processing_type: str
    product: str
    cycle: str
    relative_orbit: str
    pass_direction: str
    track_frame: str
    mode: str
    polarization: str
    source: str
    start_datetime: datetime
    end_datetime: datetime
    crid: str
    orbits: str
    coverage: str
    location: str
    version: str
    path: str

    _NFIELDS_MIN: ClassVar[int] = 13
    _NFIELDS_MAX: ClassVar[int] = 18

    @classmethod
    def from_path(cls, path: str) -> "GSLCFilename":
        """Parse a GSLC granule name (with or without extension) into fields."""
        parts = Path(path).stem.split("_")
        n = len(parts)
        if not (cls._NFIELDS_MIN <= n <= cls._NFIELDS_MAX):
            raise ValueError(
                f"Expected {cls._NFIELDS_MIN}-{cls._NFIELDS_MAX} fields, "
                f"got {n}: {Path(path).name}"
            )
        return cls(
            mission=parts[0],
            instrument=parts[1],
            processing_type=parts[2],
            product=parts[3],
            cycle=parts[4],
            relative_orbit=parts[5],
            pass_direction=parts[6],
            track_frame=parts[7],
            mode=parts[8],
            polarization=parts[9],
            source=parts[10],
            start_datetime=datetime.strptime(parts[11], _DT_FMT),
            end_datetime=datetime.strptime(parts[12], _DT_FMT),
            crid=parts[13] if n > 13 else "",
            orbits=parts[14] if n > 14 else "",
            coverage=parts[15] if n > 15 else "",
            location=parts[16] if n > 16 else "",
            version=parts[17] if n > 17 else "",
            path=str(path),
        )

    @property
    def track(self) -> str:
        """Track number (alias of ``relative_orbit``)."""
        return self.relative_orbit

    @property
    def frame(self) -> str:
        """Frame number (alias of ``track_frame``)."""
        return self.track_frame

    @property
    def date(self) -> str:
        """Acquisition date as ``YYYYMMDD``."""
        return self.start_datetime.strftime(_DATE_FMT)

    @property
    def scene_id(self) -> str:
        """``T<track>_F<frame>_<direction>`` scene identifier."""
        return f"T{self.relative_orbit}_F{self.track_frame}_{self.pass_direction}"

    def to_dataframe(self) -> pd.DataFrame:
        """Return a single-row DataFrame of the parsed fields (path excluded)."""
        d = asdict(self)
        d.pop("path")
        d["start_datetime"] = parts_str(self.start_datetime)
        d["end_datetime"] = parts_str(self.end_datetime)
        d["track"] = self.track
        d["frame"] = self.frame
        d["date"] = self.date
        d["scene_id"] = self.scene_id
        d["full_path"] = self.path
        return pd.DataFrame([d])


@dataclass(frozen=True)
class GUNWFilename:
    """Parsed fields of a NISAR GUNW granule name."""

    mission: str
    instrument: str
    processing_type: str
    product: str
    cycle1: str
    relative_orbit: str
    pass_direction: str
    track_frame: str
    cycle2: str
    mode: str
    polarization: str
    reference_start_datetime: datetime
    reference_end_datetime: datetime
    secondary_start_datetime: datetime
    secondary_end_datetime: datetime
    crid: str
    orbits: str
    coverage: str
    location: str
    version: str
    path: str

    _NFIELDS_MIN: ClassVar[int] = 15
    _NFIELDS_MAX: ClassVar[int] = 20

    @classmethod
    def from_path(cls, path: str) -> "GUNWFilename":
        """Parse a GUNW granule name (with or without extension) into fields."""
        parts = Path(path).stem.split("_")
        n = len(parts)
        if not (cls._NFIELDS_MIN <= n <= cls._NFIELDS_MAX):
            raise ValueError(
                f"Expected {cls._NFIELDS_MIN}-{cls._NFIELDS_MAX} fields, "
                f"got {n}: {Path(path).name}"
            )
        return cls(
            mission=parts[0],
            instrument=parts[1],
            processing_type=parts[2],
            product=parts[3],
            cycle1=parts[4],
            relative_orbit=parts[5],
            pass_direction=parts[6],
            track_frame=parts[7],
            cycle2=parts[8],
            mode=parts[9],
            polarization=parts[10],
            reference_start_datetime=datetime.strptime(parts[11], _DT_FMT),
            reference_end_datetime=datetime.strptime(parts[12], _DT_FMT),
            secondary_start_datetime=datetime.strptime(parts[13], _DT_FMT),
            secondary_end_datetime=datetime.strptime(parts[14], _DT_FMT),
            crid=parts[15] if n > 15 else "",
            orbits=parts[16] if n > 16 else "",
            coverage=parts[17] if n > 17 else "",
            location=parts[18] if n > 18 else "",
            version=parts[19] if n > 19 else "",
            path=str(path),
        )

    @property
    def track(self) -> str:
        """Track number (alias of ``relative_orbit``)."""
        return self.relative_orbit

    @property
    def frame(self) -> str:
        """Frame number (alias of ``track_frame``)."""
        return self.track_frame

    @property
    def ref_date(self) -> str:
        """Reference acquisition date as ``YYYYMMDD``."""
        return self.reference_start_datetime.strftime(_DATE_FMT)

    @property
    def sec_date(self) -> str:
        """Secondary acquisition date as ``YYYYMMDD``."""
        return self.secondary_start_datetime.strftime(_DATE_FMT)

    @property
    def date(self) -> str:
        """Interferogram date pair as ``<ref_date>_<sec_date>``."""
        return f"{self.ref_date}_{self.sec_date}"

    @property
    def scene_id(self) -> str:
        """``T<track>_F<frame>_<direction>`` scene identifier."""
        return f"T{self.relative_orbit}_F{self.track_frame}_{self.pass_direction}"

    def to_dataframe(self) -> pd.DataFrame:
        """Return a single-row DataFrame of the parsed fields (path excluded)."""
        d = asdict(self)
        d.pop("path")
        for key in (
            "reference_start_datetime",
            "reference_end_datetime",
            "secondary_start_datetime",
            "secondary_end_datetime",
        ):
            d[key] = parts_str(getattr(self, key))
        d["track"] = self.track
        d["frame"] = self.frame
        d["ref_date"] = self.ref_date
        d["sec_date"] = self.sec_date
        d["date"] = self.date
        d["scene_id"] = self.scene_id
        d["full_path"] = self.path
        return pd.DataFrame([d])
