"""
The example night the report and command line tests are built on
"""

import gzip
import io
from pathlib import Path

import fastavro
import numpy as np
import pandas as pd
from astropy.io import fits

NIGHT = "20261112"

CANDIDATE_FIELDS = [
    ("jd", "double", "Observation Julian date at start of exposure [days]"),
    ("fid", "int", "Filter ID (1=g; 2=R; 3=i)"),
    ("rcid", "int", "Readout channel ID [00 .. 63]"),
    ("pid", "long", "Processing ID for science image"),
    ("ra", "double", "Right Ascension of candidate [deg]"),
    ("dec", "double", "Declination of candidate [deg]"),
    ("programid", "int", "Program ID"),
    ("magpsf", "float", "Magnitude from PSF-fit photometry [mag]"),
    ("sigmapsf", "float", "1-sigma uncertainty in magpsf [mag]"),
    ("magap", "float", "Aperture mag using 14 pixel diameter aperture [mag]"),
    ("diffmaglim", "float", "Expected 5-sigma mag limit in difference image"),
    ("rb", "float", "RealBogus quality score"),
    ("drb", "float", "RealBogus quality score from deep-learning classifier"),
    ("ndethist", "int", "Number of spatially-coincident detections"),
    (
        "jdstarthist",
        "double",
        "Earliest Julian date of epoch corresponding to ndethist",
    ),
]

CUTOUT_FIELDS = ["cutoutScience", "cutoutTemplate", "cutoutDifference"]

SCHEMA = {
    "type": "record",
    "name": "ztf.alert",
    "fields": [
        {"name": "objectId", "type": "string", "doc": "object identifier"},
        {"name": "candid", "type": "long", "doc": "Candidate ID"},
        {
            "name": "candidate",
            "type": {
                "type": "record",
                "name": "ztf.alert.candidate",
                "fields": [
                    {"name": name, "type": kind, "doc": doc}
                    for name, kind, doc in CANDIDATE_FIELDS
                ],
            },
        },
        {
            "name": "prv_candidates",
            "type": ["null", {"type": "array", "items": "null"}],
        },
    ]
    + [
        {
            "name": name,
            "type": {
                "type": "record",
                "name": f"ztf.alert.{name}",
                "fields": [{"name": "stampData", "type": "bytes"}],
            },
        }
        for name in CUTOUT_FIELDS
    ],
}

ALERTS: dict[str, dict[str, list]] = {
    "ipac": {
        "objectId": ["ZTF00a", "ZTF00b", "ZTF00c"],
        "candid": [1, 2, 3],
        "jd": [1.0, 1.0, 1.0],
        "fid": [1, 1, 1],
        "rcid": [8, 8, 9],
        "pid": [11, 11, 12],
        "ra": [10.0, 10.1, 11.0],
        "dec": [20.0, 20.0, 20.0],
        "programid": [1, 1, 1],
        "magpsf": [19.5, 18.0, 19.0],
        "sigmapsf": [0.1, 0.1, 0.1],
        "magap": [19.6, 18.1, 19.1],
        "diffmaglim": [20.3, 20.3, 20.3],
        "rb": [0.9, 0.9, 0.9],
        "drb": [1.0, 1.0, 1.0],
        "ndethist": [2, 2, 2],
        "jdstarthist": [0.5, 0.5, 0.5],
    },
    "dza": {
        "objectId": ["ZTF00x"],
        "candid": [10],
        "jd": [1.0],
        "fid": [1],
        "rcid": [8],
        "pid": [11],
        "ra": [10.0],
        "dec": [20.0],
        "programid": [1],
        "magpsf": [19.5],
        "sigmapsf": [0.1],
        "magap": [19.6],
        "diffmaglim": [20.3],
        "rb": [0.9],
        "drb": [1.0],
        "ndethist": [2],
        "jdstarthist": [0.5],
    },
}


def build_cutout() -> bytes:
    """
    Build the gzipped fits of a cutout, as an alert carries it

    :return: The stamp
    """
    image = np.arange(81, dtype="float32").reshape(9, 9)

    raw = io.BytesIO()
    fits.PrimaryHDU(image).writeto(raw)

    stamp = io.BytesIO()
    with gzip.open(stamp, "wb") as gz_f:
        gz_f.write(raw.getvalue())

    return stamp.getvalue()


def write_alert(path: Path, values: dict[str, list], row: int) -> None:
    """
    Write one alert, so that the schema and cutouts of the night can be read

    :param path: Avro file to write
    :param values: Columns of the pipeline's alerts
    :param row: Row of those columns to write
    :return: None
    """
    record = {
        "objectId": values["objectId"][row],
        "candid": values["candid"][row],
        "candidate": {name: values[name][row] for name, _, _ in CANDIDATE_FIELDS},
        "prv_candidates": None,
    }
    record |= {name: {"stampData": build_cutout()} for name in CUTOUT_FIELDS}

    with open(path, "wb") as avro_f:
        fastavro.writer(avro_f, SCHEMA, [record])


def build_example(data_dir: Path) -> None:
    """
    Write a night of cached tables, and the avro files the checks read

    :param data_dir: Path to data directory
    :return: None
    """
    night_dir = data_dir / NIGHT
    alert_dirs = {"dza": night_dir / "dza", "ipac": night_dir / f"ztf_public_{NIGHT}"}

    for pipeline, values in ALERTS.items():
        alert_dirs[pipeline].mkdir(parents=True)
        for row, candid in enumerate(values["candid"]):
            write_alert(alert_dirs[pipeline] / f"{candid}.avro", values, row)
        pd.DataFrame(values).to_parquet(night_dir / f"{pipeline}.parquet")
