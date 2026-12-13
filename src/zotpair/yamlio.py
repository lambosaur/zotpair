"""YAML reading, and block-style writing with one-line maps and lists."""

from __future__ import annotations

from typing import Any

import yaml


class FlowMap(dict[str, Any]):
    """A mapping that is written on one line: `{item: KEY, folder: "A/B"}`."""


class FlowList(list[Any]):
    """A list that is written on one line: `[personal, group]`."""


class _Dumper(yaml.SafeDumper):
    pass


def _flow_map(dumper: yaml.SafeDumper, data: FlowMap) -> yaml.Node:
    return dumper.represent_mapping("tag:yaml.org,2002:map", data, flow_style=True)


_Dumper.add_representer(FlowMap, _flow_map)


def _flow_list(dumper: yaml.SafeDumper, data: FlowList) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=True)


_Dumper.add_representer(FlowList, _flow_list)


def load(text: str) -> Any:  # noqa: ANN401 - YAML can hold any value
    """Parse YAML text."""
    return yaml.safe_load(text)


def dump(data: object) -> str:
    """Return YAML text in block style, in the order of the keys.

    `FlowMap` and `FlowList` values are written on one line.
    """
    return yaml.dump(
        data,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=1000,
    )
