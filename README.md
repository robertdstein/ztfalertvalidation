# ztfalertvalidation

Compare ZTF avro alerts from the DZA pipeline and the official IPAC pipeline.

## Installation

```bash
pip install -e ".[dev]"
```

## Configuration

Copy `example.env` to `.env`, and set the parent directory holding the alerts:

```bash
ZTF_DATA_DIR=/path/to/DZAZTF
```

The alerts are expected to be laid out as one directory per night, each
containing one subdirectory per pipeline:

```
$ZTF_DATA_DIR/
    <YYYYMMDD>/
        dza/                      # DZA pipeline alerts
        ztf_public_<YYYYMMDD>/    # Official IPAC pipeline alerts
```

Consuming the DZA alerts of a night needs the credentials of their stream:

```bash
DZA_KAFKA_BROKER=dza.example.org:9092
DZA_KAFKA_USERNAME=user
DZA_KAFKA_PASSWORD=password
```

## Alert stream

```python
from ztfalertvalidation import consume_dza_alerts

consume_dza_alerts("20261112")
```

`consume_dza_alerts` authenticates against the broker with SASL over SSL,
and writes each alert into the night's `dza` directory as `<candid>.avro`. A
night is carried by three `ztf_<night>_programid<N>` topics, of which the
public alerts of program 1 are read by default; `program_ids` asks for the
others. A topic is read from its first alert, so a rerun covers the night
again from scratch. The broker grants a consumer group only if its name
begins with the username, so the alerts are read as
`<username>-ztfalertvalidation`.

## Usage

```bash
ztfalertvalidation-download 20261112
```

This consumes the DZA alerts of the night into its `dza` directory, then
downloads and unpacks the public IPAC alerts beside them. `--dza-only` and
`--ipac-only` ask for one pipeline, and `--data-dir` names the directory of
alerts.

```bash
ztfalertvalidation 20261112
```

This runs every check of the night, prints the result, and writes two files
into the night's directory: `report_<night>.html`, a single page holding the
same tables with the description of each column and a plot of one alert pair,
and `failures_<night>.csv`, one row per quadrant that only one pipeline
processed, naming the science image it read, for reading elsewhere.

| option | |
| --- | --- |
| `--download` | fetch the public IPAC alerts of the night first, from [ztf.uw.edu](https://ztf.uw.edu/alerts/public/) |
| `--data-dir` | directory of alerts, taken from `ZTF_DATA_DIR` by default |
| `--check-history` | check the columns running back over the survey, which are measured but greyed out by default |
| `--cleanup` | remove the alerts of the night once its report is written |

The first run of a night reads every avro file, which takes a few minutes. The
alert table of each pipeline and the matched pairs are then cached beside the
alerts as parquet, and later runs take seconds. Delete a `.parquet` file to
build it again.

`--cleanup` removes the `*.avro` alerts from the `dza` and
`ztf_public_<night>` directories of a night once its report is written, and
each directory itself once nothing else is left in it. Anything which is not
an alert is kept where it is. The report, the failure log and the cached
tables are kept too, so the night's numbers survive; running the checks
again needs the alerts downloaded anew.

## Server

```bash
ztfalertvalidation-serve
```

This serves the report of each night on port 8000, and validates one night a
day. The index page lists every night whose report has been written, and
`/<night>` gives that report. It also names the night due next and the time
it falls due, and carries a form asking for another night. A night is taken
only where the data directory holds no directory of that name, so one that
is already there is refused rather than fetched again. A night asked for
joins the daily runs in one queue, and they are validated one at a time. The
foot of the page carries what the validation logs, so a run can be followed
as it goes, and a failed one read back. A run that fails before it writes
anything takes the night's empty directory with it, leaving the night free
to ask for again; one that fails with alerts already downloaded keeps them. A run downloads the night from both pipelines
and writes its report and its failure log, covering the night named by the
UTC date of the run itself. `--at` sets the time of day a run falls due, as
`HH:MM` in UTC, and defaults to 18:00, by which time the night of that date
has finished. A night that fails to validate is logged, and the run of the
next day goes ahead. `--cleanup` removes the alerts of a night once its
report is written, which holds a volume to the size of one night rather than
every night served. `--port` and `--data-dir` name the port and the
directory of alerts.

## Docker

```bash
docker build -t ztfalertvalidation .
docker run --rm -p 8000:8000 -v /path/to/alerts:/data --env-file .env ztfalertvalidation
```

The image runs `ztfalertvalidation-serve`, so a container serves the reports
and validates a night each day. The alerts are read from `/data`, which
`ZTF_DATA_DIR` points at, and the reports are written back beside them. No
`.env` file is built into the image, so the broker and its credentials are
read from the environment itself; in kubernetes they are given to the pod
from a secret. Naming `ztfalertvalidation` or `ztfalertvalidation-download`
as the entry point validates or downloads a single night instead.

## Checks

| check | |
| --- | --- |
| alert volume | the number of alerts each pipeline wrote, and the space they take |
| alert columns | that both pipelines write the same columns, with the same types |
| quadrant coverage | that a quadrant both pipelines processed holds the same number of alerts |
| asymmetric failures | quadrants only one pipeline processed, and the filter of their exposure |
| alert crossmatch | alerts matched by position, within one quadrant of one exposure |
| astrometric precision | how far apart the two pipelines place a matched alert |
| limiting magnitude | the depth each pipeline reports for a quadrant |
| psf and aperture photometry | the magnitudes each pipeline measures for a matched alert |
| column agreement | every column of a matched pair, by median difference and by agreement to two decimal places |

The crossmatch, photometry and astrometry checks are measured against the MVP
requirements: more than 99% of IPAC alerts matched within 0.5 arcsec, and
agreement to within 5% in flux.

## Library

```python
from ztfalertvalidation import get_ipac_table, plot_alert_pair, write_html_report
from ztfalertvalidation.crossmatch import get_matched_pairs

df = get_ipac_table("20261112")
pairs = get_matched_pairs("20261112", ["magpsf"])
```

`get_ipac_table` and `get_dza_table` give one row per alert, with the
`candidate` fields raised to the top level; the cutouts, the previous
candidates and the forced photometry history are left out. `get_matched_pairs`
pairs each matched IPAC alert with its DZA counterpart, for the columns asked
for. A DZA object name is given a `DZA` prefix, in place of the `ZTF` one the
alert carries.
