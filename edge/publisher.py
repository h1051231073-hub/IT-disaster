"""
publisher.py
===============================================================================
Klien MQTT QoS 1 dengan exponential backoff untuk menyalurkan pesan dari
buffer lokal menuju broker Mosquitto di VPS.
===============================================================================
"""

from __future__ import annotations

import threading
import time

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None  # Ditangani eksplisit saat runtime non-dry-run


class MqttQos1Publisher:
    """Wrapper MQTT QoS 1 dengan tracking koneksi dan retry exponential backoff."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        client_id: str,
        username: str = "",
        password: str = "",
        min_backoff_sec: float = 1.0,
        max_backoff_sec: float = 60.0,
    ) -> None:
        if mqtt is None:
            raise RuntimeError(
                "Paket `paho-mqtt` belum terpasang. Jalankan `pip install paho-mqtt` atau gunakan `--dry-run`."
            )

        self.host = host
        self.port = port
        self.client_id = client_id
        self.min_backoff = min_backoff_sec
        self.max_backoff = max_backoff_sec
        self._current_backoff = min_backoff_sec
        self._next_retry_at = 0.0
        self._connected_event = threading.Event()

        if hasattr(mqtt, "CallbackAPIVersion"):
            self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        else:
            self._client = mqtt.Client(client_id=client_id)

        if username:
            self._client.username_pw_set(username, password)

        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._started = False

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        rc_val = getattr(reason_code, "value", reason_code)
        if rc_val == 0:
            self._connected_event.set()
            self._current_backoff = self.min_backoff
            print(f"[MQTT] Terhubung ke broker {self.host}:{self.port} sebagai {self.client_id}")
        else:
            self._connected_event.clear()
            print(f"[MQTT] Koneksi ditolak (reason_code={reason_code})")

    def _on_disconnect(self, client, userdata, *args) -> None:
        self._connected_event.clear()
        print("[MQTT] Koneksi broker terputus — masuk mode antre lokal + backoff.")

    @property
    def is_connected(self) -> bool:
        return self._connected_event.is_set()

    def ensure_connected(self) -> bool:
        """Upayakan koneksi tanpa memblokir alarm lokal, dengan exponential backoff."""
        if self.is_connected:
            return True

        now = time.monotonic()
        if now < self._next_retry_at:
            return False

        try:
            if not self._started:
                self._client.loop_start()
                self._started = True
                self._client.connect_async(self.host, self.port, keepalive=30)
            else:
                self._client.reconnect()
            # Tunggu singkat agar koneksi cepat terdeteksi sebelum menaikkan backoff
            if self._connected_event.wait(timeout=1.5):
                return True
        except Exception as exc:
            print(f"[MQTT WARN] Gagal terhubung ke {self.host}:{self.port} ({exc})")

        self._next_retry_at = time.monotonic() + self._current_backoff
        print(f"[MQTT BACKOFF] Coba ulang dalam {self._current_backoff:.0f}s...")
        self._current_backoff = min(self._current_backoff * 2.0, self.max_backoff)
        return False

    def publish_qos1(self, topic: str, payload_json: str, timeout_sec: float = 5.0) -> bool:
        """Kirim pesan QoS 1 dan tunggu PUBACK dari broker."""
        if not self.is_connected:
            return False
        try:
            info = self._client.publish(topic, payload=payload_json, qos=1, retain=False)
            info.wait_for_publish(timeout=timeout_sec)
            return info.is_published()
        except Exception as exc:
            print(f"[MQTT WARN] Gagal publish QoS 1: {exc}")
            return False

    def close(self) -> None:
        if self._started:
            try:
                self._client.disconnect()
            except Exception:
                pass
            self._client.loop_stop()
            self._started = False

