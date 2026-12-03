"""Enumerate selectable radio devices and local CSV recordings."""

from pathlib import Path

from serial.tools import list_ports

RECORDINGS = Path(__file__).resolve().parents[2] / "recordings"


def list_radio_ports():
    return sorted(port.device for port in list_ports.comports())


def list_recordings(directory=RECORDINGS):
    return sorted(path for path in Path(directory).glob("*")
                  if path.is_file() and path.suffix.lower() == ".csv")
