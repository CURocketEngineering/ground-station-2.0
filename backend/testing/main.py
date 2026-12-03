"""Terminal reader and hardware-free serial capture replay."""
import argparse
import json
import sys
import time
from pathlib import Path

from tabulate import tabulate

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.data_sources.DataSourceFactory import DataSourceFactory
from backend.data_sources.discovery import list_radio_ports, list_recordings
from backend.telemetry_state import TelemetryState

DEFAULT_LOG = Path(__file__).with_name("testing_data") / "serial_log.txt"


def display_value(value):
    if value is None:
        return "—"
    if isinstance(value, tuple):
        return "(" + ", ".join(display_value(component) for component in value) + ")"
    if isinstance(value, float):
        return str(round(value, 4))
    return str(value)


def replay(source, log):
    """Write bounded chunks to a pyserial loopback and drain every complete packet."""
    count = 0
    with log.open(encoding="ascii") as stream:
        for line in stream:
            data = bytes.fromhex(line)
            count += len(data)
            for i in range(0, len(data), 256):
                chunk = data[i:i + 256]
                if source.ser.write(chunk) != len(chunk):
                    raise OSError("Incomplete loopback write")
                while (reading := source.get_data()) is not None:
                    yield reading
    print(f"Replayed {count} bytes.", file=sys.stderr)


def live(source):
    while source.is_connected() and not getattr(source, "finished", False):
        reading = source.get_data()
        if reading is None:
            time.sleep(0.005)
        else:
            yield reading
    if source.last_error:
        raise OSError(source.last_error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument("--list", action="store_true", help="List CSV files and radio ports")
    select.add_argument("--csv", type=Path)
    select.add_argument("--port")
    select.add_argument("--replay-log", nargs="?", const=DEFAULT_LOG, type=Path)
    parser.add_argument("--timestamp-unit", choices=["ms", "s"], default="ms")
    parser.add_argument("--snapshot", action="store_true", help="Print latest state after each update")
    parser.add_argument("--json", action="store_true", help="Print one JSON object per update")
    args = parser.parse_args()
    if args.list:
        for path in list_recordings():
            print(f"CSV  {path}")
        for port in list_radio_ports():
            print(f"Radio  {port}")
        return
    kind = "csv" if args.csv else "radio"
    options = {"file_path": args.csv} if args.csv else {"port": args.port or "loop://"}
    source = DataSourceFactory.create_data_source(kind, timestamp_unit=args.timestamp_unit, **options)
    state = TelemetryState()
    if not source.connect():
        parser.exit(1, f"{source.last_error}\n")
    count = 0
    try:
        readings = replay(source, args.replay_log) if args.replay_log else live(source)
        for reading in readings:
            state.apply(reading)
            values = state.values if args.snapshot else reading
            if args.json:
                print(json.dumps(values))
            else:
                rows = [(name, display_value(value)) for name, value in values.items()]
                print(tabulate(rows, headers=("Field", "Value"), tablefmt="simple_grid", disable_numparse=True))
            count += 1
    except KeyboardInterrupt:
        pass
    finally:
        source.disconnect()
    print(f"Decoded {count} updates.", file=sys.stderr)


if __name__ == "__main__":
    main()
