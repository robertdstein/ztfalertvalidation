"""
Scripts for consuming DZA alerts from a kafka stream
"""

import logging
import os
from io import BytesIO
from pathlib import Path

from confluent_kafka import Consumer
from tqdm import tqdm

from ztfalertvalidation.avro import read_avro
from ztfalertvalidation.paths import DZA_DIR_NAME, get_data_dir

logger = logging.getLogger(__name__)

BROKER_KEY = "DZA_KAFKA_BROKER"
USERNAME_KEY = "DZA_KAFKA_USERNAME"
PASSWORD_KEY = "DZA_KAFKA_PASSWORD"
GROUP_KEY = "DZA_KAFKA_GROUP"
TOPIC_PREFIX_KEY = "DZA_KAFKA_TOPIC_PREFIX"

DEFAULT_GROUP = "ztfalertvalidation"
DEFAULT_TOPIC_PREFIX = "dza_"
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


def get_topic(night: str) -> str:
    """
    Get the topic carrying the DZA alerts of a night

    :param night: Night, as a 'YYYYMMDD' string
    :return: Topic
    """
    return f"{os.getenv(TOPIC_PREFIX_KEY, DEFAULT_TOPIC_PREFIX)}{night}"


def get_config() -> dict[str, str | bool]:
    """
    Get the configuration of an authenticated consumer

    The stream is read over SSL, authenticating with the username and password
    held in the environment.

    :return: Consumer configuration
    """
    return {
        "bootstrap.servers": get_credential(BROKER_KEY),
        "group.id": os.getenv(GROUP_KEY, DEFAULT_GROUP),
        "security.protocol": SECURITY_PROTOCOL,
        "sasl.mechanism": SASL_MECHANISM,
        "sasl.username": get_credential(USERNAME_KEY),
        "sasl.password": get_credential(PASSWORD_KEY),
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    }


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
    night: str, data_dir: Path | None = None, timeout: float = POLL_TIMEOUT
) -> Path:
    """
    Consume the DZA alerts of a night, and write them beside the IPAC ones

    The topic is read from its start, and offsets are left uncommitted, so a
    run covers the whole night. Each alert is named by its candid, and one
    consumed twice is written once. A broker that cannot be reached, or that
    does not carry the topic, raises rather than giving back no alerts.

    :param night: Night, as a 'YYYYMMDD' string
    :param data_dir: Path to data directory
    :param timeout: Seconds to wait for an alert before giving up on the topic
    :return: Path to the directory of alerts
    """
    topic = get_topic(night)
    alert_dir = get_data_dir(data_dir) / night / DZA_DIR_NAME
    alert_dir.mkdir(parents=True, exist_ok=True)

    consumer = Consumer(get_config())
    topics = consumer.list_topics(topic, timeout=timeout).topics

    if topics[topic].error is not None:
        err = f"The broker does not carry '{topic}': {topics[topic].error}"
        logger.error(err)
        raise RuntimeError(err)

    consumer.subscribe([topic])
    logger.info(f"Consuming '{topic}' into {alert_dir}")

    count = 0

    try:
        with tqdm(unit="alert") as progress:
            while (message := consumer.poll(timeout)) is not None:
                error = message.error()

                if error is not None:
                    err = f"Consuming '{topic}' failed: {error}"
                    logger.error(err)
                    raise RuntimeError(err)

                save_alert(message.value(), alert_dir)
                count += 1
                progress.update()
    finally:
        consumer.close()

    logger.info(f"Wrote {count} alerts to {alert_dir}")

    return alert_dir
