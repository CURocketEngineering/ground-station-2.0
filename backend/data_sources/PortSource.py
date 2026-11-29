"""Discover local serial ports and CSV recordings."""

from pathlib import Path
import platform

from serial.tools import list_ports


path_to_csv = Path(__file__).resolve().parents[2] / "recordings"


def validOS():
    os_name = platform.system()
    if os_name == "Windows":
        return 1
    if os_name in ("Darwin", "Linux"):
        return 2
    raise RuntimeError(f"Unsupported operating system: {os_name}")


def validPorts():
    validOS()
    options = sorted(port.device for port in list_ports.comports())
    if not options:
        raise RuntimeError("No valid radio ports found")
    return options


def validCSVFiles():
    options = sorted(str(path) for path in path_to_csv.glob("*")
                     if path.is_file() and path.suffix.lower() == ".csv")
    if not options:
        raise FileNotFoundError(f"No CSV recordings found in {path_to_csv}")
    return options


def dataSourcePath(sourceType):
    if sourceType in ("Serial", "Radio"):
        return validPorts()
    if sourceType == "CSV":
        return validCSVFiles()
    raise ValueError(f"Invalid data source: {sourceType}")
