"""Shared helpers for building NISAR product catalogs (GSLC / GUNW).

The GSLC and GUNW catalog builders share the same overall pipeline:
connect to DuckDB, extract metadata from CMR search results, upsert rows,
then emit JSON catalogs. Only the DuckDB schema, the filename dataclass, and
the product-specific JSON layouts differ; everything else lives here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from ..io_json import write_catalog_json  # re-exported for catalog builders

if TYPE_CHECKING:
    import duckdb

# CMR link "rel" values → catalog URL columns.
_DATA_REL = "http://esipfed.org/ns/fedsearch/1.1/data#"
_S3_REL = "http://esipfed.org/ns/fedsearch/1.1/s3#"
_BROWSE_REL = "http://esipfed.org/ns/fedsearch/1.1/browse#"
_METADATA_REL = "http://esipfed.org/ns/fedsearch/1.1/metadata#"


def create_database(db_path: str, table: str, schema: str) -> duckdb.DuckDBPyConnection:
    """Connect to a DuckDB database, creating ``table`` from ``schema`` if absent.

    Parameters
    ----------
    db_path : str
        Path to the DuckDB database file.
    table : str
        Name of the products table.
    schema : str
        Column definitions placed inside ``CREATE TABLE (...)``.

    """
    import duckdb  # lazy: only this helper needs the heavy dependency

    conn = duckdb.connect(db_path)
    conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (\n{schema}\n)")
    return conn


def _link_key(rel: str, href: str) -> str | None:
    """Return the catalog column a CMR link fills, or None for one it skips."""
    # ASF publishes the direct-access path under its own ``s3#`` rel; older
    # granules carry it as a ``data#`` link with an s3:// href.
    if rel == _S3_REL or (rel == _DATA_REL and href.startswith("s3://")):
        return "s3_url"
    if rel == _DATA_REL:
        return "url"
    if rel == _BROWSE_REL:
        return "browse_url"
    if rel == _METADATA_REL:
        return "metadata_url"
    return None


def pick_links(links) -> dict[str, dict]:
    """Return the CMR link each catalog URL column takes, by column.

    The first link of each kind wins. CMR lists a granule's own links first and
    appends collection-level ones that reuse the same ``rel`` -- the ASF and
    Earthdata search pages both arrive as ``data#`` -- so letting later links
    overwrite stores the search page instead of the granule.
    """
    picked: dict[str, dict] = {}
    for link in links or []:
        href = link.get("href", "")
        key = _link_key(link.get("rel", ""), href) if href else None
        if key is not None:
            picked.setdefault(key, link)
    return picked


def extract_urls(links) -> dict:
    """Map a granule's CMR links to url / s3_url / browse_url / metadata_url."""
    return {key: link["href"] for key, link in pick_links(links).items()}


def slim_catalog_entry(entry: dict) -> dict:
    """Keep only what a catalog row reads from an atom-JSON entry.

    An entry lists ~47 links (every browse PNG, KML, QA file and log, over
    HTTPS and S3) and takes ~38 kB in memory; a row reads the id, the name and
    the (at most four) links :func:`pick_links` chooses.

    >>> entry = {"id": "G1-ASF", "title": "g", "updated": "2026-12-08",
    ...          "links": [{"rel": _DATA_REL, "href": "https://x/g.h5", "type": "a"},
    ...                    {"rel": _DATA_REL, "href": "https://x/g.kml"},
    ...                    {"rel": "other", "href": "https://x/g.log"}]}
    >>> slim = slim_catalog_entry(entry)
    >>> slim["id"], slim["title"], [link["href"] for link in slim["links"]]
    ('G1-ASF', 'g', ['https://x/g.h5'])
    """
    return {
        "id": entry.get("id", ""),
        "title": entry.get("title", ""),
        "links": [
            {"rel": link.get("rel", ""), "href": link["href"]}
            for link in pick_links(entry.get("links")).values()
        ],
    }


def extract_metadata(
    df: pd.DataFrame, filename_cls, logger: logging.Logger
) -> pd.DataFrame:
    """Extract catalog metadata rows from CMR search results.

    Parameters
    ----------
    df : pd.DataFrame
        CMR search results with ``granule_id``, ``name`` and ``links`` columns.
    filename_cls : type
        ``GSLCFilename`` or ``GUNWFilename`` used to parse the granule name.
    logger : logging.Logger
        Logger for progress / parse warnings.

    """
    logger.info("Extracting metadata from search results...")

    rows = []
    for _, row in df.iterrows():
        name = row["name"]
        try:
            filename_obj = filename_cls.from_path(name)
        except Exception as e:
            logger.warning(f"Could not extract metadata from {name}: {e}")
            continue

        fields = filename_obj.to_dataframe().iloc[0].to_dict()
        # ``to_dataframe`` renders the timestamps for display; the catalog
        # columns are TIMESTAMP, so put the parsed datetimes back.
        fields.update(
            {k: v for k, v in vars(filename_obj).items() if isinstance(v, datetime)}
        )

        rows.append(
            {
                "id": name.replace(".h5", ""),  # filename without extension as ID
                "granule_id": row["granule_id"],
                **extract_urls(row.get("links", [])),
                **fields,
                "inserted_at": datetime.now(timezone.utc),
            }
        )

    metadata_df = pd.DataFrame(rows)
    logger.info(f"Extracted metadata from {len(metadata_df)} products")
    return metadata_df


def update_database(
    conn: duckdb.DuckDBPyConnection,
    metadata_df: pd.DataFrame,
    table: str,
    logger: logging.Logger,
) -> None:
    """Insert/replace ``metadata_df`` rows into ``table``, matching by column name.

    The frame's column order comes from the filename dataclass, not from the
    table, so a positional ``SELECT *`` would insert each value into whichever
    column happens to sit at that index. Columns the granules carry no value
    for -- ``s3_url`` when CMR lists no direct-access link, say -- are inserted
    as NULL.
    """
    logger.info("Updating database with metadata...")
    columns = [row[0] for row in conn.execute(f"DESCRIBE {table}").fetchall()]

    extra = [c for c in metadata_df.columns if c not in columns]
    if extra:
        logger.debug(f"Columns not in {table}, not stored: {extra}")

    # duckdb resolves ``aligned`` from this frame's locals via replacement scan.
    aligned = metadata_df.reindex(columns=columns)  # noqa: F841
    column_list = ", ".join(columns)
    conn.execute(
        f"INSERT OR REPLACE INTO {table} ({column_list}) "
        f"SELECT {column_list} FROM aligned"
    )
    conn.commit()

    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    logger.info(f"Database now contains {count} products in {table}")


def generate_track_frame_json(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    output_dir: str,
    prefix: str,
) -> None:
    """Write the shared ``<prefix>_tracks.json`` and ``<prefix>_frames.json``."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    tracks_df = conn.execute(f"""
    SELECT DISTINCT track, pass_direction
    FROM {table}
    ORDER BY track::INTEGER, pass_direction
    """).fetchdf()

    tracks: dict = {}
    for _, row in tracks_df.iterrows():
        tracks.setdefault(row["track"], []).append(row["pass_direction"])
    write_catalog_json(output_dir, f"{prefix}_tracks.json", "tracks", tracks)

    frames_df = conn.execute(f"""
    SELECT DISTINCT track, frame, pass_direction
    FROM {table}
    ORDER BY track::INTEGER, frame::INTEGER, pass_direction
    """).fetchdf()

    frames: dict = {}
    for _, row in frames_df.iterrows():
        frames.setdefault(f"T{row['track']}_{row['pass_direction']}", []).append(
            row["frame"]
        )
    write_catalog_json(output_dir, f"{prefix}_frames.json", "frames", frames)
