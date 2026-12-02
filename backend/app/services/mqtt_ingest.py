"""Optional MQTT live telemetry ingestion.

Disabled by default (`MQTT_ENABLED=false`). When enabled, the subscriber listens on
`MQTT_TOPIC` (default `drone/telemetry/+`), validates each JSON payload with the
same Pydantic schema as CSV/JSON upload and persists it through the shared
ingestion path. A missing broker or the optional `paho-mqtt` package only logs a
warning; it never stops the API from starting.
"""

import json
import logging
import threading
from typing import Any

from app.core.config import Settings
from app.db.session import SessionLocal
from app.services.telemetry import ingest_telemetry, parse_telemetry_json

logger = logging.getLogger(__name__)


class MqttTelemetrySubscriber:
    def __init__(self, cfg: Settings) -> None:
        self._cfg = cfg
        self._client: Any = None
        self._thread: threading.Thread | None = None
        self._started = False

    @property
    def running(self) -> bool:
        return self._started

    def start(self) -> bool:
        if not self._cfg.mqtt_enabled or self._started:
            return self._started
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            logger.warning(
                "MQTT ingestion is enabled but 'paho-mqtt' is not installed "
                "(pip install -e '.[mqtt]'); live telemetry stays disabled"
            )
            return False

        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._cfg.mqtt_client_id,
        )
        if self._cfg.mqtt_username:
            client.username_pw_set(
                self._cfg.mqtt_username, self._cfg.mqtt_password or None
            )
        client.on_connect = self._on_connect
        client.on_message = self._on_message
        client.on_disconnect = self._on_disconnect

        try:
            client.connect_async(self._cfg.mqtt_host, self._cfg.mqtt_port, keepalive=30)
            client.loop_start()
        except Exception as exc:  # noqa: BLE001 - broker absence must not break startup
            logger.warning(
                "MQTT telemetry ingestion could not start (%s:%s): %s",
                self._cfg.mqtt_host,
                self._cfg.mqtt_port,
                exc,
            )
            return False

        self._client = client
        self._started = True
        logger.info(
            "MQTT telemetry ingestion subscribed to %s on %s:%s",
            self._cfg.mqtt_topic,
            self._cfg.mqtt_host,
            self._cfg.mqtt_port,
        )
        return True

    def stop(self) -> None:
        if self._client is None:
            return
        try:
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to stop the MQTT telemetry subscriber")
        finally:
            self._client = None
            self._started = False

    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason: Any) -> None:
        if getattr(reason, "is_failure", False):
            logger.warning("MQTT connection refused: %s", reason)
            return
        client.subscribe(self._cfg.mqtt_topic, qos=1)
        logger.info("MQTT connected; subscribed to %s", self._cfg.mqtt_topic)

    def _on_disconnect(
        self, client: Any, userdata: Any, flags: Any, reason: Any, properties: Any = None
    ) -> None:
        logger.warning("MQTT telemetry subscriber disconnected: %s", reason)

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        try:
            payload = message.payload.decode("utf-8")
            body = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring non-JSON MQTT telemetry on %s: %s", message.topic, exc)
            return

        topic_drone = message.topic.rsplit("/", 1)[-1] if message.topic else None
        rows = body if isinstance(body, list) else body.get("records", [body])
        if isinstance(body, dict) and "records" not in body:
            rows = [body]
        if not isinstance(rows, list):
            logger.warning("Ignoring MQTT telemetry with unexpected shape: %s", type(body))
            return

        parsed = parse_telemetry_json(json.dumps({"records": rows}))
        for record in parsed.records:
            if not record.drone_id and topic_drone:
                record.drone_id = topic_drone

        if not parsed.records:
            for rejection in parsed.rejections:
                logger.warning("Rejected MQTT telemetry: %s", rejection.reason)
            return

        with SessionLocal() as db:
            try:
                result = ingest_telemetry(db, parsed.records, cfg=self._cfg)
                db.commit()
            except Exception:  # noqa: BLE001 - a bad message must not stop the loop
                db.rollback()
                logger.exception("Failed to persist MQTT telemetry")
                return
        logger.info(
            "MQTT telemetry accepted=%s duplicates=%s rejected=%s",
            result.accepted,
            result.duplicates,
            len(parsed.rejections),
        )


_subscriber: MqttTelemetrySubscriber | None = None


def start_mqtt_ingest(cfg: Settings) -> MqttTelemetrySubscriber | None:
    global _subscriber
    if not cfg.mqtt_enabled:
        return None
    _subscriber = MqttTelemetrySubscriber(cfg)
    _subscriber.start()
    return _subscriber


def stop_mqtt_ingest() -> None:
    global _subscriber
    if _subscriber is not None:
        _subscriber.stop()
        _subscriber = None
