"""Write the deterministic, clearly-labelled simulated telemetry sample.

Usage:
    python scripts/make_sample_telemetry.py samples/telemetry_simulated.csv
    python scripts/make_sample_telemetry.py data/telemetry/demo.csv --start 2026-12-02T10:00:00Z
"""

import argparse
import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

FIELDS = [
    "drone_id",
    "timestamp",
    "latitude",
    "longitude",
    "altitude_m",
    "speed_mps",
    "heading_deg",
    "battery_percent",
    "flight_status",
    "camera_status",
    "gps_status",
    "simulated",
]


def sample_rows(drone_id: str, start: datetime, count: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(count):
        rows.append(
            {
                "drone_id": drone_id,
                "timestamp": (start + timedelta(seconds=2 * index)).isoformat().replace(
                    "+00:00", "Z"
                ),
                "latitude": round(51.5 + index * 0.00012, 5),
                "longitude": round(-0.12 + index * 0.00010, 5),
                "altitude_m": 120.0 + (index % 4) * 1.5,
                "speed_mps": 0.0 if index in {0, 5, 9} else 7.5,
                "heading_deg": 90 + index * 2,
                "battery_percent": max(60, 96 - index),
                "flight_status": "hovering" if index == 5 else "in_flight",
                "camera_status": "degraded" if index in {7, 8} else "ok",
                "gps_status": "ok",
                "simulated": "true",
            }
        )
    return rows


def write_sample(path: Path, *, drone_id: str, start: datetime, count: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sample_rows(drone_id, start, count))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--drone-id", default="SIM-DRONE-01")
    parser.add_argument("--start", default="2026-12-02T10:00:00Z")
    parser.add_argument("--rows", type=int, default=10)
    args = parser.parse_args()

    start = datetime.fromisoformat(args.start.replace("Z", "+00:00")).astimezone(UTC)
    path = write_sample(
        args.output, drone_id=args.drone_id, start=start, count=max(1, args.rows)
    )
    print(f"Wrote {path} ({args.rows} simulated rows, drone {args.drone_id})")


if __name__ == "__main__":
    main()
