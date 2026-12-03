"""Latest values for a single source session."""
from .data_sources.data_names.registry import load_fields


class TelemetryState:
    def __init__(self):
        fields = load_fields()
        names = {field["id"]: field["name"] for field in fields}
        self.scalar_names = [field["name"] for field in fields if field["type"] == "single"]
        self.groups = {field["name"]: tuple(names[i] for i in field["data"])
                       for field in fields if field["type"] == "group"}
        self.reset()

    def __getattr__(self, name):
        """Read a telemetry field such as state.ALTITUDE from the current snapshot."""
        values = vars(self).get("values", {})
        if name in values:
            return values[name]
        raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")

    def reset(self):
        self.values = dict.fromkeys(self.scalar_names)
        self.values.update(dict.fromkeys(self.groups))

    def apply(self, reading):
        self.values.update(reading)
        for group, components in self.groups.items():
            if any(name in reading for name in components):
                self.values[group] = tuple(self.values[name] for name in components)
