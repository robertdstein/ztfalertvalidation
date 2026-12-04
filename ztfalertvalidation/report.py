"""
Scripts for reporting the result of each check
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from jinja2 import Template

from ztfalertvalidation.checks import (
    compare_columns,
    compare_depth,
    compare_photometry,
    compare_quadrants,
    compare_values,
    compare_volume,
    fraction_within,
    get_exposure_filters,
    get_quadrant_depth,
    list_asymmetric_failures,
)
from ztfalertvalidation.checks.photometry import PRIMARY_MAG_COLUMN
from ztfalertvalidation.checks.quadrants import N_QUADRANTS, count_exposures
from ztfalertvalidation.checks.values import (
    AGREEMENT_LABEL,
    AGREEMENT_LABELS,
    CHECK_HISTORY,
    HISTORY_GROUP,
    SOLAR_SYSTEM_GROUP,
)
from ztfalertvalidation.crossmatch import (
    get_matched_dza_table,
    get_matched_ipac_table,
)
from ztfalertvalidation.plots import render_alert_svg
from ztfalertvalidation.tables import get_dza_table, get_ipac_table

logger = logging.getLogger(__name__)

N_WORST = 10
NO_NUMBER = "—"

# too wide for a terminal, and the report carries them
WIDE_COLUMNS = ["description"]
MVP_MATCH_FRACTION = 0.99
MVP_SEPARATION_ARCSEC = 0.5
MVP_FLUX_FRACTION = 0.05
# the table rounds agreement to 100.0% from here up
FULL_AGREEMENT = 0.9995
AGREEMENT_BANDS = {
    "agree-full": FULL_AGREEMENT,
    "agree-high": 0.99,
    "agree-mid": 0.9,
}
AGREEMENT_COLUMN = AGREEMENT_LABEL
VALUE_TITLES = {
    "": "Column agreement",
    SOLAR_SYSTEM_GROUP: "Solar system columns",
    HISTORY_GROUP: "History columns",
}
VALUE_TEXTS = {
    "": (
        "One row per column of an alert, over every matched pair of the "
        "night. A column of numbers agrees when both values round to the "
        "same two decimal places, and any other column when the two are "
        "equal. The object name and the candid are left out. The history and "
        "solar system columns are tabled separately below."
    ),
    SOLAR_SYSTEM_GROUP: (
        "The columns describing the nearest known solar system object "
        "within 30 arcsec, over the same matched pairs."
    ),
    HISTORY_GROUP: (
        "The columns counting back over the survey, over the same matched "
        "pairs. jdendhist is not among them."
    ),
}
HISTORY_NOTES = {
    False: (
        " The two pipelines do not share a history. These are measured but "
        "not checked, and are greyed out."
    ),
    True: " These are checked like any other column.",
}
PHOTOMETRY_TITLES = {
    "magpsf": "PSF photometry",
    "magap": "Aperture photometry",
}


@dataclass
class Section:
    """
    One check, as it appears in the report
    """

    title: str
    text: str
    table: pd.DataFrame
    summary: dict[str, str]
    message: str
    classes: pd.DataFrame | None = None
    image: str = ""


def format_number(value: float) -> str:
    """
    Render a number for the report, or a dash where there is none

    The dash is the character itself rather than an html entity, since the
    same table is printed as text and written into the page.

    :param value: Number to render
    :return: The number, to three figures
    """
    return NO_NUMBER if pd.isna(value) else f"{value:.3g}"


def band_of(agreement: float, checked: bool = True) -> str:
    """
    Get the css class a column's agreement falls in

    :param agreement: Fraction of pairs whose values agree
    :param checked: Whether the column is being checked at all
    :return: Css class for the cell
    """
    if not checked:
        return "agree-ignored"

    for name, limit in AGREEMENT_BANDS.items():
        if agreement >= limit:
            return name

    return "agree-low"


def render_table(table: pd.DataFrame, classes: pd.DataFrame | None = None) -> str:
    """
    Render a table as html, giving each cell the class the caller asks for

    :param table: Table to render
    :param classes: Css class of each cell, if any are to be coloured
    :return: The table, as html
    """
    head = "".join(
        f"<th>{x}</th>" for x in [table.index.name or ""] + list(table.columns)
    )
    rows = []
    cell_classes = None if classes is None else classes.to_dict()

    for name, row in table.iterrows():
        cells = ""
        for column, value in row.items():
            style = ""
            if cell_classes is not None:
                style = f' class="{cell_classes[column][name]}"'
            cells += f"<td{style}>{value}</td>"
        rows.append(f"<tr><th>{name}</th>{cells}</tr>")

    return (
        f"<table><thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def agree(count: int) -> str:
    """
    Match the verb to the number of columns it counts

    :param count: Number of columns
    :return: The verb
    """
    return "agrees" if count == 1 else "agree"


def verdict(passed: bool) -> str:
    """
    Say whether a requirement is met

    :param passed: Whether the requirement is met
    :return: Word to use in a message
    """
    return "is met" if passed else "is not met"


def get_programids(night: str, data_dir: Path | None = None) -> list[int]:
    """
    List the observing programs the alerts of a night come from

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Program ids, of either pipeline
    """
    programs = set()
    for table in [get_ipac_table(night, data_dir), get_dza_table(night, data_dir)]:
        programs |= set(table["programid"].unique())

    return sorted(int(x) for x in programs)


def volume_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report the number of alerts and the volume of data of each pipeline

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = compare_volume(night, data_dir)

    alerts = df["n_alerts"]
    volume = df["volume_gb"]
    by_count = alerts["dza"] / alerts["ipac"] - 1

    text = (
        "The number of avro files each pipeline wrote for the night, their "
        "total size on disk, and the mean size of one alert."
    )

    message = (
        f"DZA produced {abs(by_count):.2%} "
        f"{'more' if by_count > 0 else 'fewer'} alerts than IPAC."
    )

    table = df.round(2).rename(
        index={"dza": "DZA", "ipac": "IPAC"},
        columns={
            "n_alerts": "alerts",
            "volume_gb": "volume (GB)",
            "mean_alert_kb": "mean alert (kB)",
        },
    )

    summary = {
        "Alerts (DZA / IPAC)": f"{alerts['dza']:,} / {alerts['ipac']:,}",
        "Data volume (DZA / IPAC)": (
            f"{volume['dza']:.1f} GB / {volume['ipac']:.1f} GB"
        ),
    }

    return Section("Alert volume", text, table, summary, message)


def quadrant_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report how the two pipelines agree on each exposure quadrant

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = compare_quadrants(night, data_dir)

    # a comparison against NA is NA, which .all() skips over
    read_out = df.dropna()
    both = read_out[(read_out > 0).all(axis="columns")]

    counts = {
        "quadrants in the night": len(df),
        "with no alerts from either pipeline": len(df) - len(read_out),
        "with alerts from both pipelines": len(both),
        "with alerts from IPAC only": int((df["n_dza"] == 0).sum()),
        "with alerts from DZA only": int((df["n_ipac"] == 0).sum()),
    }
    identical = int((both["n_dza"] == both["n_ipac"]).sum())
    counts["of those from both, with identical counts"] = identical
    counts["of those from both, with differing counts"] = len(both) - identical

    shares = [x / len(df) for x in list(counts.values())[:5]] + [
        identical / len(both),
        (len(both) - identical) / len(both),
    ]

    table = pd.DataFrame(
        {
            "quadrants": list(counts.values()),
            "share": [f"{x:.1%}" for x in shares],
        },
        index=list(counts),
    )

    difference = (both["n_dza"] - both["n_ipac"]).abs()
    differing = len(both) - identical

    text = (
        "Both pipelines see the same raw images. Alerts of one exposure share "
        "a Julian date, and each quadrant read out for that exposure has its "
        "own rcid. A quadrant is one detector readout. The share of the "
        "first five rows is of all the night's quadrants, and of the last two "
        "is of the quadrants both pipelines processed."
    )

    message = (
        f"{identical / len(both):.1%} of the quadrants both pipelines "
        f"processed yield an identical number of alerts. Of the {differing} "
        f"that differ, {int((difference == 1).sum())} differ by one alert and "
        f"{int((difference > 1).sum())} by more, the largest difference being "
        f"{int(difference.max())} alerts. "
        f"{(difference <= 1).mean():.2%} of shared quadrants agree to within "
        "one alert."
    )

    summary = {
        "Exposures": f"{count_exposures(df):,}",
        "Quadrants processed by both": (
            f"{len(both):,} ({len(both) / len(df):.1%} of the night)"
        ),
    }

    return Section("Quadrant coverage", text, table, summary, message)


def describe_filters(failures: pd.DataFrame) -> str:
    """
    Say which filters the affected quadrants were taken in

    :param failures: Quadrants only one pipeline processed
    :return: One sentence, or nothing where no quadrant is affected
    """
    if failures.empty:
        return ""

    by_filter = failures["filter"].value_counts()
    worst = by_filter.index[0]

    return (
        f" {by_filter[worst] / len(failures):.0%} of the affected quadrants "
        f"were taken in the {worst} filter: "
        f"{', '.join(f'{x} in {y}' for y, x in by_filter.items())}."
    )


def failure_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report the quadrants only one pipeline processed

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = list_asymmetric_failures(night, data_dir)
    quadrants = compare_quadrants(night, data_dir)

    ipac_only = int(df["n_dza"].eq(0).sum())
    dza_only = int(df["n_ipac"].eq(0).sum())
    n_exposures = count_exposures(quadrants)
    affected = df.index.get_level_values("jd").nunique()

    per_exposure = (
        df.assign(ipac_only=df["n_dza"] == 0, dza_only=df["n_ipac"] == 0)
        .groupby(level="jd")[["ipac_only", "dza_only"]]
        .sum()
    )
    table = (
        per_exposure.assign(total=per_exposure.sum(axis="columns"))
        .nlargest(N_WORST, "total")
        .sort_index()
        .rename(
            columns={
                "ipac_only": "quadrants IPAC only",
                "dza_only": "quadrants DZA only",
                "total": "quadrants affected",
            }
        )
    )
    table.insert(
        0,
        "filter",
        get_exposure_filters(night, data_dir).reindex(table.index).to_numpy(),
    )
    table.index = [f"{x:.6f}" for x in table.index]

    text = (
        "One row per exposure, counting the quadrants of that exposure that "
        "only one pipeline produced alerts for, and the filter it was taken "
        f"in. The {N_WORST} exposures with the most affected quadrants are "
        "listed, by Julian date; the rest are in the table on disk."
    )

    message = (
        f"{affected / n_exposures:.1%} of exposures have at least one quadrant "
        f"(out of {N_QUADRANTS}) which was only processed successfully by one "
        f"of the two pipelines. Of the night's quadrants, "
        f"{ipac_only / len(quadrants):.1%} were processed by IPAC alone and "
        f"{dza_only / len(quadrants):.1%} by DZA alone."
    ) + describe_filters(df)

    summary = {
        "Quadrants only IPAC processed": (
            f"{ipac_only:,} ({ipac_only / len(quadrants):.1%})"
        ),
        "Quadrants only DZA processed": (
            f"{dza_only:,} ({dza_only / len(quadrants):.1%})"
        ),
    }

    return Section("Asymmetric processing failures", text, table, summary, message)


def crossmatch_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report how the alerts of the two pipelines map onto each other

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    ipac = get_matched_ipac_table(night, data_dir)
    dza = get_matched_dza_table(night, data_dir)
    quadrants = list_asymmetric_failures(night, data_dir)

    counts = {}
    for name, df, column in [("IPAC", ipac, "DZAdist"), ("DZA", dza, "IPACdist")]:
        unmatched = int((df[column] >= MVP_SEPARATION_ARCSEC).sum()) + int(
            df[column].isna().sum()
        )
        counts[name] = [
            len(df),
            len(df) - unmatched,
            unmatched,
            int(quadrants[f"n_{name.lower()}"].sum()),
            unmatched - int(quadrants[f"n_{name.lower()}"].sum()),
        ]

    table = pd.DataFrame(
        counts,
        index=[
            "alerts",
            f'matched (within {MVP_SEPARATION_ARCSEC}")',
            "unmatched",
            "unmatched on a one-sided quadrant",
            "unmatched on a shared quadrant",
        ],
    )
    table["IPAC share"] = [f"{x / len(ipac):.2%}" for x in counts["IPAC"]]

    matched = counts["IPAC"][1] / len(ipac)
    text = (
        "Alerts are matched by position within one quadrant of one "
        "exposure. "
        f"An alert counts as matched when its counterpart lies within "
        f'{MVP_SEPARATION_ARCSEC}", the separation the MVP requires. The last '
        "row counts alerts on a quadrant both pipelines processed that have "
        "no counterpart within it. The shares are of IPAC alerts."
    )

    message = (
        f"{matched:.2%} of IPAC alerts have a DZA match within "
        f'{MVP_SEPARATION_ARCSEC}". The MVP requires more than '
        f"{MVP_MATCH_FRACTION:.0%} of IPAC alerts to be matched. This "
        f"requirement {verdict(matched > MVP_MATCH_FRACTION)}."
    )

    summary = {
        f'Alerts matched (within {MVP_SEPARATION_ARCSEC}")': (
            f"{counts['IPAC'][1]:,} ({matched:.2%} of IPAC alerts)"
        ),
    }

    return Section("Alert crossmatch", text, table, summary, message)


def astrometry_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report how closely the two pipelines agree on where an alert is

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    separations = get_matched_ipac_table(night, data_dir)["DZAdist"].dropna()

    quantiles = {
        "median": separations.median(),
        "90th percentile": separations.quantile(0.9),
        "99th percentile": separations.quantile(0.99),
        "maximum": separations.max(),
    }
    table = pd.DataFrame(
        {"separation (arcsec)": [f"{x:.4f}" for x in quantiles.values()]},
        index=list(quantiles),
    )

    beyond = int((separations >= MVP_SEPARATION_ARCSEC).sum())
    text = (
        "How far apart the two pipelines place the same alert, over every "
        "matched pair. These are separations between the two pipelines, not "
        "absolute astrometry."
    )

    message = (
        f"The 99th percentile separation is "
        f'{quantiles["99th percentile"]:.4f}", within the '
        f'{MVP_SEPARATION_ARCSEC}" the MVP requires. {beyond} of '
        f"{len(separations):,} matched pairs lie beyond "
        f'{MVP_SEPARATION_ARCSEC}", the furthest at {quantiles["maximum"]:.4f}".'
    )

    return Section("Astrometric precision", text, table, {}, message)


def depth_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report how deep each pipeline reaches in each quadrant

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = compare_depth(night, data_dir)
    differences = df.iloc[:, 0]
    quadrants = len(get_quadrant_depth(night, data_dir))

    table = pd.DataFrame(
        {"limiting magnitude difference": [f"{x:.6f}" for x in differences]},
        index=df.index,
    )

    text = (
        "The difference between the limiting magnitudes the two pipelines "
        "report for a quadrant, over the quadrants both processed. Every "
        "alert of a quadrant carries the same limiting magnitude."
    )

    message = (
        f"Over {quadrants:,} quadrants, the limiting magnitudes agree to "
        f"within {differences.iloc[-1]:.6f} magnitudes at the 99th percentile."
    )

    return Section("Limiting magnitude", text, table, {}, message)


def photometry_section(
    night: str, column: str, data_dir: Path | None = None
) -> Section:
    """
    Report how closely the two pipelines agree on one magnitude of an alert

    :param night: Night, as a 'YYYYMMDD' string
    :param column: Magnitude to compare, such as 'magpsf'
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = compare_photometry(night, column, data_dir)
    agreeing, pairs = fraction_within(night, MVP_FLUX_FRACTION, column, data_dir)

    table = pd.DataFrame(
        {
            "flux difference": [f"{x:.4%}" for x in df["flux difference"]],
            "magnitude difference": [f"{x:.6f}" for x in df["magnitude difference"]],
        },
        index=df.index,
    )

    text = (
        f"The difference between the {column} the two pipelines measure for "
        "one matched alert, as a fraction of the flux and as a magnitude."
    )

    message = (
        f"{agreeing:,} of {pairs:,} matched pairs agree to within "
        f"{MVP_FLUX_FRACTION:.0%} in flux, which the MVP requires, leaving "
        f"{pairs - agreeing} that do not."
    )

    summary = (
        {
            f"Alerts within {MVP_FLUX_FRACTION:.0%} in flux": (
                f"{agreeing / pairs:.3%} of matched pairs"
            )
        }
        if column == PRIMARY_MAG_COLUMN
        else {}
    )

    return Section(PHOTOMETRY_TITLES[column], text, table, summary, message)


def column_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Report whether the two pipelines write the same columns

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    df = compare_columns(night, data_dir)

    counts = {
        "in both pipelines": int(df["ipac"].notna().sum() & df["dza"].notna().sum()),
        "only in IPAC": int((df["ipac"].notna() & df["dza"].isna()).sum()),
        "only in DZA": int((df["dza"].notna() & df["ipac"].isna()).sum()),
        "with a differing type": int(
            (df["ipac"].notna() & df["dza"].notna() & ~df["agrees"]).sum()
        ),
    }
    table = pd.DataFrame({"columns": list(counts.values())}, index=list(counts))

    text = (
        "The columns of an unpacked alert, with the type each pipeline's "
        "schema gives them. The cutouts, the previous "
        "candidates and the forced photometry history are left out, as they "
        "are when an alert is unpacked."
    )

    missing = len(df) - int(df["agrees"].sum())
    message = (
        f"{int(df['agrees'].sum())} of {len(df)} columns are written by both "
        f"pipelines with the same type"
        + (
            "."
            if missing == 0
            else f", leaving {missing} that are not: "
            f"{', '.join(df.index[~df['agrees']])}."
        )
    )

    return Section("Alert columns", text, table, {}, message)


def value_section(
    night: str,
    group: str = "",
    data_dir: Path | None = None,
    check_history: bool = CHECK_HISTORY,
) -> Section:
    """
    Report how closely each column of a matched alert agrees

    :param night: Night, as a 'YYYYMMDD' string
    :param group: Group of columns to report, or all the rest by default
    :param data_dir: Path to data directory
    :param check_history: Whether a history column counts as checked
    :return: Section of the report
    """
    values = compare_values(night, data_dir, check_history)
    df = values[values["group"] == group].sort_values(
        ["checked", AGREEMENT_COLUMN, "median difference"],
        ascending=[False, True, True],
    )

    table = pd.DataFrame(
        {
            **{
                label: [f"{x:.1%}" for x in df[label]]
                for label in AGREEMENT_LABELS.values()
            },
            "median difference": [format_number(x) for x in df["median difference"]],
            "99th pct difference": [
                format_number(x) for x in df["99th percentile difference"]
            ],
            "description": df["description"],
        },
        index=df.index,
    )

    bands = [
        band_of(x, checked) for x, checked in zip(df[AGREEMENT_COLUMN], df["checked"])
    ]
    classes = pd.DataFrame({x: bands for x in table.columns}, index=table.index)

    full = int((df[AGREEMENT_COLUMN] >= FULL_AGREEMENT).sum())
    poor = int((df[AGREEMENT_COLUMN] < 0.9).sum())
    message = (
        f"{full} of {len(df)} columns {agree(full)} to two decimal places "
        f"for at least {FULL_AGREEMENT:.2%} of matched pairs, and {poor} "
        f"{agree(poor)} for fewer than 90% of them."
    )

    described = VALUE_TEXTS[group]
    if group == HISTORY_GROUP:
        described += HISTORY_NOTES[check_history]

    return Section(VALUE_TITLES[group], described, table, {}, message, classes)


def alert_section(night: str, data_dir: Path | None = None) -> Section:
    """
    Show one alert of each pipeline for the same source

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :return: Section of the report
    """
    svg, pair = render_alert_svg(night, data_dir=data_dir)

    text = (
        "One matched pair of alerts, IPAC above and DZA below. Each row "
        "holds the fields of the alert, its science, template and difference "
        "cutouts, and the photometry of its previous candidates. The pair "
        "is drawn at random from those with more than one prior detection, "
        "where both pipelines give the same ndethist and jdstarthist."
    )

    message = f"IPAC candid {pair[0]}, DZA candid {pair[1]}."

    return Section("An alert pair", text, pd.DataFrame(), {}, message, image=svg)


def build_sections(
    night: str,
    data_dir: Path | None = None,
    check_history: bool = CHECK_HISTORY,
) -> list[Section]:
    """
    Run every check and report it

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :param check_history: Whether a history column counts as checked
    :return: Sections of the report
    """
    return [
        volume_section(night, data_dir),
        column_section(night, data_dir),
        quadrant_section(night, data_dir),
        failure_section(night, data_dir),
        crossmatch_section(night, data_dir),
        astrometry_section(night, data_dir),
        depth_section(night, data_dir),
        photometry_section(night, PRIMARY_MAG_COLUMN, data_dir),
        photometry_section(night, "magap", data_dir),
        value_section(night, data_dir=data_dir, check_history=check_history),
        value_section(night, SOLAR_SYSTEM_GROUP, data_dir, check_history),
        value_section(night, HISTORY_GROUP, data_dir, check_history),
        alert_section(night, data_dir),
    ]


def build_summary(sections: list[Section], night: str) -> pd.DataFrame:
    """
    Collect the headline numbers the sections offer

    :param sections: Sections of the report
    :param night: Night, as a 'YYYYMMDD' string
    :return: Table of one row per headline number
    """
    rows = {"Night": night}
    for section in sections:
        rows |= section.summary

    return pd.DataFrame({"value": list(rows.values())}, index=list(rows))


TEMPLATE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ZTF alert validation &mdash; {{ night }}</title>
<style>
:root {
  --ink: #16181d;
  --faint: #6b7280;
  --rule: #e2e5ea;
  --panel: #f7f8fa;
  --page: #ffffff;
  --accent: #2f6f9f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --ink: #e6e8ec;
    --faint: #9aa1ad;
    --rule: #2e333c;
    --panel: #1a1d23;
    --page: #11131a;
    --accent: #6fa8d0;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 3rem 1.5rem 6rem;
  background: var(--page);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica,
    Arial, sans-serif;
  font-size: 16px;
  line-height: 1.65;
}
main { max-width: 46rem; margin: 0 auto; }
h1 {
  font-size: 1.6rem;
  font-weight: 600;
  letter-spacing: -0.01em;
  margin: 0 0 0.3rem;
}
h2 {
  font-size: 1.05rem;
  font-weight: 600;
  margin: 3rem 0 0.6rem;
  padding-top: 1.5rem;
  border-top: 1px solid var(--rule);
}
.sub { color: var(--faint); font-size: 0.9rem; margin: 0 0 2.5rem; }
p { margin: 0 0 1.1rem; }
.summary {
  background: var(--panel);
  border: 1px solid var(--rule);
  border-radius: 6px;
  padding: 0.4rem 1.2rem;
}
table {
  border-collapse: collapse;
  width: 100%;
  font-size: 0.9rem;
  margin: 0.4rem 0 0;
}
th, td {
  text-align: right;
  padding: 0.42rem 0.6rem;
  border-bottom: 1px solid var(--rule);
}
th:first-child, td:first-child { text-align: left; }
thead th {
  color: var(--faint);
  font-weight: 500;
  font-size: 0.8rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
tbody tr:last-child td { border-bottom: none; }
td { font-variant-numeric: tabular-nums; }
.summary table { font-size: 0.95rem; }
.summary thead { display: none; }
.summary td:last-child { font-weight: 600; }
.agree-full { background: rgba(38, 140, 86, 0.16); }
.agree-high { background: rgba(140, 160, 40, 0.16); }
.agree-mid { background: rgba(200, 130, 30, 0.20); }
.agree-low { background: rgba(190, 60, 60, 0.20); }
.agree-ignored { color: var(--faint); }
td.description, .agree-full, .agree-high, .agree-mid, .agree-low,
.agree-ignored {
  white-space: normal;
}
.figure svg { width: 100%; height: auto; display: block; }
.figure { margin-top: 0.6rem; }
.message {
  border-left: 3px solid var(--accent);
  background: var(--panel);
  padding: 0.75rem 1rem;
  margin: 1.4rem 0 0;
  font-size: 0.95rem;
}
footer {
  color: var(--faint);
  font-size: 0.8rem;
  margin-top: 4rem;
}
</style>
</head>
<body>
<main>

<h1>ZTF alert validation</h1>
<p class="sub">Night {{ night }} &middot; DZA pipeline against the official
IPAC pipeline &middot; programid {{ programids }} &middot;
generated {{ generated }}</p>

<div class="summary">
{{ summary }}
</div>

{% for section in sections %}
<h2>{{ section.title }}</h2>
<p>{{ section.text }}</p>
{{ section.html }}
<div class="figure">{{ section.image }}</div>
<p class="message">{{ section.message }}</p>
{% endfor %}

<footer>
Each check reads the cached alert tables of the night. The full tables are on
disk beside the alerts, as parquet.
</footer>

</main>
</body>
</html>
""")


def print_report(sections: list[Section], night: str) -> None:
    """
    Print the report of a night

    :param sections: Sections of the report
    :param night: Night, as a 'YYYYMMDD' string
    :return: None
    """
    print(build_summary(sections, night).to_string())

    for section in sections:
        print(f"\n{section.title}")
        print("-" * len(section.title))

        if len(section.table):
            print(section.table.drop(columns=WIDE_COLUMNS, errors="ignore").to_string())

        print(f"\n{section.message}")


def render_html(sections: list[Section], night: str, programids: list[int]) -> str:
    """
    Render the sections of a night as one self-contained html page

    :param sections: Sections of the report
    :param night: Night, as a 'YYYYMMDD' string
    :param programids: Observing programs the alerts come from
    :return: The page
    """
    return TEMPLATE.render(
        night=night,
        programids=", ".join(str(x) for x in programids),
        generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        summary=render_table(build_summary(sections, night)),
        sections=[
            {
                "title": x.title,
                "text": x.text,
                "html": render_table(x.table, x.classes) if len(x.table) else "",
                "image": x.image,
                "message": x.message,
            }
            for x in sections
        ],
    )


def write_html_report(night: str, path: Path, data_dir: Path | None = None) -> None:
    """
    Run every check of a night and write the report as an html page

    :param night: Night, as a 'YYYYMMDD' string
    :param path: Path of the html file to write
    :param data_dir: Path to data directory
    :return: None
    """
    sections = build_sections(night, data_dir)
    programids = get_programids(night, data_dir)

    path.write_text(render_html(sections, night, programids), encoding="utf-8")

    logger.info(f"Wrote report to {path}")
