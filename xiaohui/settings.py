"""Read both AstrBot object groups and pre-grouping flat configurations."""

from __future__ import annotations

from copy import deepcopy


# Extension groups stay namespaced under their own key.
GROUPS = (
    "participation", "chime", "judgment", "review", "style",
    "pictures", "search", "lore", "memory", "context", "tavern",
)


def settings(config):
    if not config:
        return {}
    # AstrBot prunes keys absent from the schema before plugin initialization.
    # Keep old fields hidden for upgrades, and mirror them for a rollback.
    schema = getattr(config, "schema", None) or {}
    first = not config.get("grouped_settings")
    changed = False
    flat = {}
    for group in GROUPS:
        fields = config.get(group)
        if not isinstance(fields, dict):
            continue
        for name, value in fields.items():
            if name in config and name in schema:
                default = schema[name]["default"]
                if first and value == default and config[name] != default:
                    value = fields[name] = deepcopy(config[name])
                elif config[name] != value:
                    config[name] = deepcopy(value)
                    changed = True
            flat[name] = value
    if flat and (first or changed) and callable(getattr(config, "save_config", None)):
        config["grouped_settings"] = True
        config.save_config()
    return {**config, **flat}
