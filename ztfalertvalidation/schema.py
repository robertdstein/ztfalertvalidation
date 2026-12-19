"""
Scripts for reading the schema the alerts of a pipeline were written with
"""

import json
import logging
from pathlib import Path

import pandas as pd
from fastavro import reader

from ztfalertvalidation.avro import DROPPED_FIELDS
from ztfalertvalidation.paths import get_dza_dir, get_ipac_dir, get_night_dir

logger = logging.getLogger(__name__)

CANDIDATE_FIELD = "candidate"
DZA_SCHEMA_FILE = "dza_schema.json"
IPAC_SCHEMA_FILE = "ipac_schema.json"


def load_alert_schema(alert_dir: Path) -> dict:
    """
    Load the schema the alerts of a directory were written with

    Every alert of a night shares one schema, so the first file gives it.

    :param alert_dir: Directory of avro alerts
    :return: Schema of an alert
    """
    paths = sorted(alert_dir.glob("*.avro"))

    if len(paths) == 0:
        err = f"Found no avro files in '{alert_dir}'"
        logger.error(err)
        raise FileNotFoundError(err)

    with open(paths[0], "rb") as avro_f:
        schema = reader(avro_f).writer_schema

    if not isinstance(schema, dict):
        err = (
            f"Expected a record schema in '{paths[0]}', "
            f"but found a {type(schema).__name__}"
        )
        logger.error(err)
        raise ValueError(err)

    return schema


def load_cached_schema(schema_path: Path, alert_dir: Path | None = None) -> dict:
    """
    Load the schema of a pipeline, reading an alert of it only once

    The schema is written to json beside the cached tables, so the columns of
    a night can still be described once its alerts have been removed.

    :param schema_path: Json file caching the schema
    :param alert_dir: Directory of alerts to read, where none is cached
    :return: Schema of an alert
    """
    if schema_path.exists():
        logger.info(f"Reading cached schema from {schema_path}")
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        if not isinstance(schema, dict):
            err = (
                f"Expected a record schema in '{schema_path}', "
                f"but found a {type(schema).__name__}"
            )
            logger.error(err)
            raise ValueError(err)

        return schema

    if alert_dir is None:
        err = f"Found no schema cached at '{schema_path}'"
        logger.error(err)
        raise FileNotFoundError(err)

    schema = load_alert_schema(alert_dir)

    logger.info(f"Caching schema to {schema_path}")
    schema_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")

    return schema


def get_fields(schema: dict) -> pd.DataFrame:
    """
    Get the field of each column of the table an alert is unpacked into

    The candidate fields are raised to the top level, as unpack_record does,
    and the fields it drops are left out.

    :param schema: Schema of an alert
    :return: Table of one row per column, with its type and description
    """
    fields: dict[str, dict] = {}
    for field in schema["fields"]:
        if field["name"] == CANDIDATE_FIELD:
            fields |= {x["name"]: x for x in field["type"]["fields"]}
        elif field["name"] not in DROPPED_FIELDS:
            fields[field["name"]] = field

    return pd.DataFrame(
        {
            "type": [str(x["type"]) for x in fields.values()],
            "description": [x.get("doc", "") for x in fields.values()],
        },
        index=pd.Index(list(fields), name="column"),
    )


def get_dza_fields(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    Get the field of each column of the DZA alerts of a night

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Table of one row per column, with its type and description
    """
    schema_path = get_night_dir(night, data_dir) / DZA_SCHEMA_FILE
    alert_dir = None if schema_path.exists() else get_dza_dir(night, data_dir)

    return get_fields(load_cached_schema(schema_path, alert_dir))


def get_ipac_fields(night: str, data_dir: Path | None = None) -> pd.DataFrame:
    """
    Get the field of each column of the IPAC alerts of a night

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Table of one row per column, with its type and description
    """
    schema_path = get_night_dir(night, data_dir) / IPAC_SCHEMA_FILE
    alert_dir = None if schema_path.exists() else get_ipac_dir(night, data_dir)

    return get_fields(load_cached_schema(schema_path, alert_dir))
