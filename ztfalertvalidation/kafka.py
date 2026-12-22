"""
Scripts for consuming DZA alerts from a kafka stream
"""

import logging
import os
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path

from confluent_kafka import OFFSET_BEGINNING, Consumer, TopicPartition
from tqdm import tqdm

from ztfalertvalidation.avro import read_avro
from ztfalertvalidation.paths import DZA_DIR_NAME, get_data_dir

logger = logging.getLogger(__name__)

BROKER_KEY = "DZA_KAFKA_BROKER"
USERNAME_KEY = "DZA_KAFKA_USERNAME"
PASSWORD_KEY = "DZA_KAFKA_PASSWORD"

GROUP_SUFFIX = "ztfalertvalidation"
TOPIC_PATTERN = "ztf_{night}_programid{programid}"
DEFAULT_PROGRAM_IDS = (1,)
SECURITY_PROTOCOL = "SASL_SSL"
SASL_MECHANISM = "SCRAM-SHA-512"
POLL_TIMEOUT = 30.0


def get_credential(key: str) -> str:
    """
    Get a kafka credential from the environment

    :param key: Environment variable holding the credential
    :return: Credential
    """
    value = os.getenv(key)

    if value is None:
        err = f"'{key}' environment variable not set"
        logger.error(err)
        raise ValueError(err)

    return value


def get_topics(
    night: str, program_ids: Sequence[int] = DEFAULT_PROGRAM_IDS
) -> list[str]:
    """
    Get the topics carrying the alerts of a night

    A night is carried by three topics, one for each program. The comparison
    runs on the public alerts of program 1, so that topic is read by default.

    :param night: Night, as a 'YYYYMMDD' string
    :param program_ids: Programs to read
    :return: Topics of the night
    """
    return [TOPIC_PATTERN.format(night=night, programid=x) for x in program_ids]


def check_topics(consumer: Consumer, topics: list[str], timeout: float) -> None:
    """
    Confirm that the broker can be reached, and that it carries the topics

    :param consumer: Consumer to ask for the topics
    :param topics: Topics to look for
    :param timeout: Seconds to wait for the broker
    :return: None
    """
    available = consumer.list_topics(timeout=timeout).topics
    missing = [x for x in topics if x not in available]

    if len(missing) > 0:
        err = f"The broker does not carry {missing}"
        logger.error(err)
        raise RuntimeError(err)


def rewind(consumer: Consumer, partitions: list[TopicPartition]) -> None:
    """
    Take each partition assigned to a consumer from its first alert

    :param consumer: Consumer being assigned the partitions
    :param partitions: Partitions assigned
    :return: None
    """
    for partition in partitions:
        partition.offset = OFFSET_BEGINNING

    consumer.assign(partitions)


def get_config() -> dict[str, str | bool]:
    """
    Get the configuration of an authenticated consumer

    The stream is read over SSL, authenticating with the username and password
    held in the environment. The broker grants a consumer group only if its
    name begins with the username, so the group carries it as a prefix.

    :return: Consumer configuration
    """
    username = get_credential(USERNAME_KEY)

    return {
        "bootstrap.servers": get_credential(BROKER_KEY),
        "group.id": f"{username}-{GROUP_SUFFIX}",
        "security.protocol": SECURITY_PROTOCOL,
        "sasl.mechanism": SASL_MECHANISM,
        "sasl.username": username,
        "sasl.password": get_credential(PASSWORD_KEY),
        "enable.auto.commit": False,
    }


def count_alerts(consumer: Consumer, topics: list[str], timeout: float) -> int:
    """
    Count the alerts the broker carries across the partitions of each topic

    :param consumer: Consumer to ask for the offsets
    :param topics: Topics to count
    :param timeout: Seconds to wait for the broker
    :return: Number of alerts the broker carries
    """
    metadata = consumer.list_topics(timeout=timeout).topics
    total = 0

    for topic in topics:
        for partition in metadata[topic].partitions:
            low, high = consumer.get_watermark_offsets(
                TopicPartition(topic, partition), timeout=timeout, cached=False
            )
            total += high - low

    return total


def save_alert(message: bytes, alert_dir: Path) -> Path:
    """
    Write one alert of the stream to a file named by its candid

    :param message: Alert, as the avro bytes carried by a message
    :param alert_dir: Directory to write into
    :return: Path of the file written
    """
    records = read_avro(BytesIO(message))

    if len(records) != 1:
        err = f"Expected one alert per message, but found {len(records)}"
        logger.error(err)
        raise ValueError(err)

    path = alert_dir / f"{records[0]['candid']}.avro"
    path.write_bytes(message)

    return path


def consume_dza_alerts(
    night: str,
    data_dir: Path | None = None,
    program_ids: Sequence[int] = DEFAULT_PROGRAM_IDS,
    timeout: float = POLL_TIMEOUT,
) -> Path:
    """
    Consume the DZA alerts of a night, and write them beside the IPAC ones

    Each topic asked for is read from its first alert, whatever offsets the
    consumer group has committed, so a run covers the whole night. Each alert
    is named by its candid, and one consumed twice is written once. A broker
    that cannot be reached, that is missing a topic of the night, or that
    gives up fewer alerts than it carries raises rather than giving back a
    short night.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :param program_ids: Programs to read
    :param timeout: Seconds to wait for an alert before giving up on the topics
    :return: Path to the directory of alerts
    """
    alert_dir = get_data_dir(data_dir) / night / DZA_DIR_NAME
    alert_dir.mkdir(parents=True, exist_ok=True)

    consumer = Consumer(get_config())
    topics = get_topics(night, program_ids)
    check_topics(consumer, topics, timeout)

    available = count_alerts(consumer, topics, timeout)

    consumer.subscribe(topics, on_assign=rewind)
    logger.info(f"Consuming {topics} into {alert_dir}")

    count = 0

    try:
        with tqdm(total=available, unit="alert") as progress:
            while (message := consumer.poll(timeout)) is not None:
                error = message.error()

                if error is not None:
                    err = f"Consuming {topics} failed: {error}"
                    logger.error(err)
                    raise RuntimeError(err)

                value = message.value()

                if value is None:
                    err = f"Found a message carrying no alert in {topics}"
                    logger.error(err)
                    raise ValueError(err)

                save_alert(value, alert_dir)
                count += 1
                progress.update()
    finally:
        consumer.close()

    if count < available:
        err = (
            f"Consumed {count} of the {available} alerts "
            f"the broker carries for {topics}"
        )
        logger.error(err)
        raise RuntimeError(err)

    logger.info(f"Wrote {count} alerts to {alert_dir}")

    return alert_dir
