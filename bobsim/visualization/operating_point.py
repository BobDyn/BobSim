"""Capture exact native frame coordinates for a single operating point."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from bobsim.visualization.from_results import (
    AXLE_LINKS, CORNERS, FRAME_ALIASES, LINK_GROUPS, STYLE, frame_paths, wheel_frames,
)


def capture_contract(package: Path) -> dict:
    """Resolve supported geometry against the compiled model's variable table."""
    names = {v.attrib['name'] for v in ET.parse(package / '_build/model_init.xml').iter('ScalarVariable')}
    signals: set[str] = set()
    points, tires, missing = {}, {}, []
    for (corner, point), frame in frame_paths('chassis.').items():
        candidates = [frame] + [frame.replace(a, b) for a, b in FRAME_ALIASES.items() if a in frame]
        columns = next(([f'{f}.r_0[{i}]' for i in range(1, 4)] for f in candidates
                        if all(f'{f}.r_0[{i}]' in names for i in range(1, 4))), None)
        if columns:
            points[f'{corner}_{point}'] = columns
            signals.update(columns)
        else:
            missing.append(f'{corner}_{point}')
    links = {group: [[f'{c}_{a}', f'{c}_{b}'] for c in CORNERS for a, b in pairs
                     if f'{c}_{a}' in points and f'{c}_{b}' in points]
             for group, pairs in LINK_GROUPS.items()}
    links['chassis'] = [[f'{a[0]}_{a[1]}', f'{b[0]}_{b[1]}'] for a, b in AXLE_LINKS
                        if f'{a[0]}_{a[1]}' in points and f'{b[0]}_{b[1]}' in points]
    for corner, frame in wheel_frames('chassis.').items():
        axle, side = CORNERS[corner]
        x = [f'{frame}.R.T[1,{i}]' for i in range(1, 4)]
        y = [f'{frame}.R.T[2,{i}]' for i in range(1, 4)]
        radius = f'chassis.{axle}.{side}Tire.pTire.force.setup.UNLOADED_RADIUS'
        width = f'chassis.{axle}.{side}Tire.wheelModel.voluminousWheel.width'
        if all(n in names for n in x + y + [radius, width]) and f'{corner}_WheelCenter' in points:
            tires[corner] = dict(center=f'{corner}_WheelCenter', x=x, y=y, radius_signal=radius, width_signal=width)
            signals.update(x + y + [radius, width])
    if not points or len(tires) != 4:
        raise ValueError('Export does not provide all four wheel poses for this viewer')
    return dict(signals=sorted(signals), points=points, links=links, tires=tires, missing=missing, style=STYLE)


def scene_config(contract: dict, values: dict) -> dict:
    """Build a one-frame scene without reconstructing or approximating geometry."""
    tires = {}
    for corner, spec in contract['tires'].items():
        tires[corner] = {k: spec[k] for k in ('center', 'x', 'y')}
        tires[corner].update(radius=values[spec['radius_signal']], width=values[spec['width_signal']])
    return dict(style=contract['style'], render=dict(static=True),
                geometry=dict(points=contract['points'], links=contract['links'], tires=tires),
                camera=dict(attach_to='rl_WheelCenter', forward_pair=['rl_WheelCenter', 'fl_WheelCenter']),
                representation='BobLib MBD operating point · captured native frames')
