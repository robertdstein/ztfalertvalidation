"""
Tests for consuming DZA alerts from a kafka stream
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from helpers import ALERTS, NIGHT, write_alert

from ztfalertvalidation.avro import load_avro
from ztfalertvalidation.kafka import (
    BROKER_KEY,
    GROUP_SUFFIX,
    PASSWORD_KEY,
    USERNAME_KEY,
    consume_dza_alerts,
    count_alerts,
    get_config,
    get_topics,
    save_alert,
)

CREDENTIALS = {
    BROKER_KEY: "dza.example.org:9092",
    USERNAME_KEY: "example-user",
    PASSWORD_KEY: "example-password",
}


class TestKafka(unittest.TestCase):
    """Tests for consuming DZA alerts from a kafka stream"""

    def test_alert_is_saved_by_candid(self):
        """Test that the avro carried by a message is written under its candid"""
        values = ALERTS["dza"]
        candid = values["candid"][0]

        with TemporaryDirectory() as temp_dir:
            alert_dir = Path(temp_dir)
            message = alert_dir / "message.avro"
            write_alert(message, values, 0)

            path = save_alert(message.read_bytes(), alert_dir)

            self.assertEqual(path.name, f"{candid}.avro")
            self.assertEqual(load_avro(path)[0]["candid"], candid)

    def test_config_carries_credentials(self):
        """Test that the consumer authenticates with the credentials in the env"""
        with patch.dict("os.environ", CREDENTIALS):
            config = get_config()

        self.assertEqual(config["bootstrap.servers"], CREDENTIALS[BROKER_KEY])
        self.assertEqual(config["sasl.username"], CREDENTIALS[USERNAME_KEY])
        self.assertEqual(config["sasl.password"], CREDENTIALS[PASSWORD_KEY])
        self.assertEqual(
            config["group.id"], f"{CREDENTIALS[USERNAME_KEY]}-{GROUP_SUFFIX}"
        )

    def test_missing_credential_raises(self):
        """Test that a credential missing from the environment raises"""
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ValueError):
                get_config()

    def test_the_alerts_of_each_partition_are_counted(self):
        """Test that the alerts a broker carries are counted over its topics"""
        topic = get_topics(NIGHT)[0]
        consumer = MagicMock()
        consumer.list_topics.return_value.topics = {
            topic: SimpleNamespace(partitions={0: None, 1: None})
        }
        consumer.get_watermark_offsets.side_effect = [(0, 10), (5, 12)]

        self.assertEqual(count_alerts(consumer, [topic], 1.0), 17)

    def test_a_short_run_raises(self):
        """Test that consuming fewer alerts than the broker carries raises"""
        topic = get_topics(NIGHT)[0]

        with patch("ztfalertvalidation.kafka.Consumer") as consumer_class:
            consumer = consumer_class.return_value
            consumer.list_topics.return_value.topics = {
                topic: SimpleNamespace(partitions={0: None})
            }
            consumer.get_watermark_offsets.return_value = (0, 7)
            consumer.poll.return_value = None

            with TemporaryDirectory() as temp_dir:
                with patch.dict("os.environ", CREDENTIALS):
                    with self.assertRaises(RuntimeError) as short:
                        consume_dza_alerts(NIGHT, Path(temp_dir))

        self.assertIn("Consumed 0 of the 7 alerts", str(short.exception))
