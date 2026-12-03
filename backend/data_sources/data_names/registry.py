from pathlib import Path

import yaml


def load_fields():
    path = Path(__file__).with_name("data_names_v03.yaml")
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)["data_names"]
