"""
node_muka_air.py
===============================================================================
Simulator node sensor ultrasonik HC-SR04 untuk Kabupaten Sintang (SIMULASI).
Bekerja sebagai perangkat Edge lengkap:
1. Menghasilkan tinggi muka air simulasi (berlabel `SIMULASI` & `is_simulated=True`).
2. Mengevaluasi ambang Waspada/Siaga/Awas secara lokal (TANPA ketergantungan cloud).
3. Menyimpan setiap pesan (dengan `msg_id` UUID unik + UTC ISO-8601) ke SQLite
   buffer persisten dengan antrean berprioritas (`Alarm > Terbaru > Riwayat`).
4. Mengirim ke broker Mosquitto VPS via MQTT QoS 1 dengan backoff; hanya menghapus
   pesan dari SQLite setelah mendapat PUBACK.
===============================================================================
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from buffer import PriorityBuffer  # noqa: E402
from publisher import MqttQos1Publisher  # noqa: E402


def generate_water_level(mode: str, step: int, fixed_cm: float | None) -> float:
    """Bangkitkan pembacaan muka air simulasi (cm) sesuai skenario uji."""
    if fixed_cm is not None:
        return round(fixed_cm, 2)
    if mode == "normal":
        return round(315.0 + random.uniform(-6.0, 6.0), 2)
    if mode == "rising":
        # Naik bertahap dari 350 cm -> > 500 cm untuk memperagakan Waspada -> Siaga -> Awas
        return round(min(535.0, 350.0 + step * 12.0 + random.uniform(-2.0, 2.0)), 2)
    if mode == "wave":
        return round(410.0 + 85.0 * math.sin(step / 3.0) + random.uniform(-3.0, 3.0), 2)
    return 430.0


def run_simulator(args: argparse.Namespace) -> None:
    buf = PriorityBuffer(config.SQLITE_PATH, max_rows=config.BUFFER_MAX_ROWS)
    publisher = None

    if not args.dry_run:
        publisher = MqttQos1Publisher(
            host=config.MQTT_BROKER_HOST,
            port=config.MQTT_BROKER_PORT,
            client_id=f"{args.node_id}-py",
            username=config.MQTT_USERNAME,
            password=config.MQTT_PASSWORD,
        )

    print("=== Simulator Node Muka Air Edge [SIMULASI] ===")
    print(f"Node ID      : {args.node_id} (Kab. Sintang)")
    print(f"Mode         : {args.mode} | Interval: {args.interval}s | Dry-run: {args.dry_run}")
    print(f"SQLite Buffer: {config.SQLITE_PATH} (tersisa dari sesi sebelumnya: {buf.count()} pesan)")
    if not args.dry_run:
        print(f"Target MQTT  : {config.MQTT_BROKER_HOST}:{config.MQTT_BROKER_PORT}")

    step = 0
    try:
        while args.count == 0 or step < args.count:
            water_cm = generate_water_level(args.mode, step, args.water_cm)
            distance_cm = round(max(5.0, config.SENSOR_MOUNT_HEIGHT_CM - water_cm), 2)
            local_status, is_alarm, alarm_desc = config.evaluate_local_alarm(water_cm)

            msg_id = str(uuid.uuid4())
            recorded_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            topic = (
                f"{config.MQTT_TOPIC_PREFIX}/{args.node_id}/alarm"
                if is_alarm
                else f"{config.MQTT_TOPIC_PREFIX}/{args.node_id}/telemetry"
            )

            payload = {
                "msg_id": msg_id,
                "node_id": args.node_id,
                "recorded_at_utc": recorded_utc,
                "distance_cm": distance_cm,
                "water_level_cm": water_cm,
                "local_status": local_status,
                "is_alarm": is_alarm,
                "is_simulated": True,
                "label": "SIMULASI",
                "source_device": "python-sim",
            }

            print(
                f"\n[#{step + 1} | {recorded_utc}] Muka Air={water_cm:.1f} cm "
                f"(Jarak={distance_cm:.1f} cm) -> [LOKAL] {local_status}: {alarm_desc}"
            )

            accepted = buf.enqueue(
                msg_id=msg_id,
                node_id=args.node_id,
                recorded_at_utc=recorded_utc,
                distance_cm=distance_cm,
                water_level_cm=water_cm,
                local_status=local_status,
                is_alarm=is_alarm,
                topic=topic,
                payload=payload,
            )
            if not accepted:
                print("[BUFFER WARN] Penuh oleh alarm! Telemetri non-alarm ditahan agar alarm aman.")

            # Coba kirim antrean dari prioritas tertinggi jika bukan dry-run
            if publisher is not None and publisher.ensure_connected():
                while True:
                    batch = buf.peek_next_batch(limit=10)
                    if not batch:
                        break
                    sent_any = False
                    for item in batch:
                        ok = publisher.publish_qos1(item.topic, item.payload_json)
                        if ok:
                            buf.ack_delete(item.msg_id)
                            sent_any = True
                            print(
                                f"  [ACK] Terkirim prio={item.priority} ({'ALARM' if item.is_alarm else 'DATA'}) "
                                f"msg_id={item.msg_id[:8]}..."
                            )
                        else:
                            print("  [HOLD] Belum ada PUBACK — tahan di SQLite.")
                            break
                    if not sent_any:
                        break

            st = buf.stats()
            print(
                f"  [BUFFER] Total={st['total']} (P1 Alarm={st['p1_alarm']}, "
                f"P2 Terbaru={st['p2_latest']}, P3 Riwayat={st['p3_history']})"
            )

            step += 1
            if args.count == 0 or step < args.count:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nDihentikan oleh pengguna (antrean SQLite tetap tersimpan aman di disk).")
    finally:
        if publisher is not None:
            publisher.close()
        buf.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulator Edge Node Muka Air (SIMULASI) + SQLite + MQTT QoS 1.")
    parser.add_argument("--node-id", default=config.EDGE_NODE_ID, help="ID node sensor simulasi.")
    parser.add_argument("--mode", choices=["normal", "rising", "wave", "manual"], default="rising")
    parser.add_argument("--water-cm", type=float, default=None, help="Nilai muka air tetap (cm) untuk mode manual.")
    parser.add_argument("--interval", type=float, default=5.0, help="Interval pembacaan (detik).")
    parser.add_argument("--count", type=int, default=0, help="Jumlah iterasi (0 = jalan terus).")
    parser.add_argument("--dry-run", action="store_true", help="Uji lokal & SQLite buffer tanpa koneksi broker MQTT.")
    args = parser.parse_args()
    run_simulator(args)


if __name__ == "__main__":
    main()

