"""
subscriber.py
===============================================================================
Subscriber MQTT QoS 1 -> PostGIS Fog (`kapuas_fog`).
Aturan keras (README bagian 2 & 4.3):
- Menerima pesan dari topik `kapuas/ews/#` dengan QoS 1.
- Menyimpan secara idempoten: `INSERT ... ON CONFLICT (msg_id) DO NOTHING`.
- Mempertahankan `is_simulated` agar data perangkat simulasi tetap berlabel.
===============================================================================
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as fog_db  # noqa: E402

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

INSERT_SQL = """
INSERT INTO sensor_readings (
    msg_id, node_id, recorded_at, distance_cm, water_level_cm,
    local_status, priority, is_alarm, is_simulated, source_device
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (msg_id) DO NOTHING
RETURNING id;
"""


def parse_and_validate(raw_payload: bytes) -> dict:
    data = json.loads(raw_payload.decode("utf-8"))
    # Validasi UUID msg_id agar format benar sebelum masuk PostGIS
    msg_id = str(uuid.UUID(str(data["msg_id"])))
    recorded_utc = str(data.get("recorded_at_utc", ""))
    if not recorded_utc or recorded_utc.startswith("1970-"):
        recorded_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    status = str(data["local_status"]).upper()
    if status not in ("NORMAL", "WASPADA", "SIAGA", "AWAS"):
        raise ValueError(f"local_status tidak valid: {status}")

    priority = int(data.get("priority", 1 if data.get("is_alarm") else 2))
    if priority not in (1, 2, 3):
        priority = 2

    return {
        "msg_id": msg_id,
        "node_id": str(data["node_id"]),
        "recorded_at": recorded_utc,
        "distance_cm": float(data["distance_cm"]),
        "water_level_cm": float(data["water_level_cm"]),
        "local_status": status,
        "priority": priority,
        "is_alarm": bool(data.get("is_alarm", status != "NORMAL")),
        "is_simulated": bool(data.get("is_simulated", True)),
        "source_device": str(data.get("source_device", "unknown")),
    }


class FogSubscriber:
    def __init__(self) -> None:
        fog_db.load_dotenv()
        self.broker_host = os.getenv("MQTT_BROKER_HOST", "localhost")
        self.broker_port = int(os.getenv("MQTT_BROKER_PORT", "1883"))
        self.mqtt_user = os.getenv("MQTT_USERNAME", "")
        self.mqtt_pass = os.getenv("MQTT_PASSWORD", "")
        self.topic = f"{os.getenv('MQTT_TOPIC_PREFIX', 'kapuas/ews/sintang')}/#"
        self.pg_conn = fog_db.connect_postgis("fog")

    def _ensure_pg(self) -> None:
        if getattr(self.pg_conn, "closed", 0) != 0:
            self.pg_conn = fog_db.connect_postgis("fog")

    def handle_message(self, topic: str, raw_payload: bytes) -> None:
        record = parse_and_validate(raw_payload)
        self._ensure_pg()
        with self.pg_conn:
            with self.pg_conn.cursor() as cur:
                cur.execute(
                    INSERT_SQL,
                    (
                        record["msg_id"],
                        record["node_id"],
                        record["recorded_at"],
                        record["distance_cm"],
                        record["water_level_cm"],
                        record["local_status"],
                        record["priority"],
                        record["is_alarm"],
                        record["is_simulated"],
                        record["source_device"],
                    ),
                )
                row = cur.fetchone()
        if row is not None:
            print(
                f"[FOG INSERT id={row[0]}] {record['node_id']} | {record['water_level_cm']:.1f}cm "
                f"| {record['local_status']} (prio={record['priority']}) | msg={record['msg_id'][:8]}..."
            )
        else:
            print(f"[FOG IDEMPOTEN] Duplikat msg_id={record['msg_id'][:8]}... diabaikan (ON CONFLICT DO NOTHING)")

    def run_forever(self) -> None:
        if mqtt is None:
            raise RuntimeError("Paket `paho-mqtt` belum terpasang. Jalankan `pip install -r requirements.txt`.")

        if hasattr(mqtt, "CallbackAPIVersion"):
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="kapuas-fog-subscriber")
        else:
            client = mqtt.Client(client_id="kapuas-fog-subscriber")

        if self.mqtt_user:
            client.username_pw_set(self.mqtt_user, self.mqtt_pass)

        def on_connect(cli, userdata, flags, reason_code, properties=None):
            print(f"[FOG MQTT] Terhubung ke {self.broker_host}:{self.broker_port}; subscribe '{self.topic}' QoS 1")
            cli.subscribe(self.topic, qos=1)

        def on_message(cli, userdata, msg):
            try:
                self.handle_message(msg.topic, msg.payload)
            except Exception as exc:
                print(f"[FOG ERROR] Gagal memproses pesan pada topik {msg.topic}: {exc}")

        client.on_connect = on_connect
        client.on_message = on_message
        client.reconnect_delay_set(min_delay=1, max_delay=30)

        print(f"=== Fog Subscriber -> PostGIS ({fog_db.get_db_params('fog')['dbname']}) ===")
        client.connect(self.broker_host, self.broker_port, keepalive=30)
        try:
            client.loop_forever()
        except KeyboardInterrupt:
            print("\nSubscriber Fog dihentikan.")
        finally:
            client.disconnect()
            self.pg_conn.close()


if __name__ == "__main__":
    FogSubscriber().run_forever()

