"""Compact execution specifications, derived from the saved simulation setup."""
from __future__ import annotations

import math

import yaml


def specification(analysis: dict) -> list[list[str]]:
    """Return labelled procedure settings for review without starting a solver."""
    from app.server import data_services as data
    from app.server.registry import BASE_CONFIG_SPECS

    try:
        config = yaml.safe_load(analysis.get('config_text', '{}')) or {}
    except yaml.YAMLError:
        return [['Setup', 'Invalid configuration']]
    if not isinstance(config, dict):
        return [['Setup', 'Invalid configuration']]
    workflow = analysis.get('workflow_id')
    if config.get("engine") == "BobLib.LiteDirect" and workflow in {"ggv", "ymd"}:
        generation = config["generation"]
        sampling = (f"{generation['directions']} directions" if workflow == "ggv"
                    else "9 sideslips × 13 steering angles")
        return [["Speeds", ", ".join(map(str, generation["speeds_mps"])) + " m/s"],
                ["Sampling", sampling]]
    if workflow == 'ggv':
        try:
            reference = f"{float(config.get('report', {}).get('reference_speed_mps', 15)):g} m/s"
        except (AttributeError, TypeError, ValueError):
            reference = 'Invalid reference speed'
        return [['Speed range', 'Automatic · 9 slices through each vehicle’s drivetrain speed limit'],
                ['Sampling', 'Continuation · 161 lateral stations'],
                ['Reference speed', reference]]
    spec = BASE_CONFIG_SPECS.get(workflow)
    if not spec:
        return []
    result = []
    for field in spec.fields:
        if field.group not in {'Procedure', 'Sweep', 'Input', 'Run'}:
            continue
        try:
            value = data._get_nested(config, field.path)
        except (KeyError, IndexError, TypeError):
            continue
        unit = field.unit or ''
        scale = 1.0
        if unit == 'rad':
            unit, scale = 'deg', 180 / math.pi
        elif unit == 'm':
            unit, scale = 'mm', 1000

        def display(item):
            return f'{item * scale:.4g}' if isinstance(item, (int, float)) else str(item)

        text = ', '.join(display(v) for v in value) if isinstance(value, list) else display(value)
        result.append([field.label, f'{text} {unit}'.strip()])
    return result
