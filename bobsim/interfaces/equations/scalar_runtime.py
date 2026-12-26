"""Transform scalar-rotor BobLib equations into the existing 49 trim coordinates.

The compiler orders states differently in each assembly. BobSim uses world
velocities, XYZ angle rates and a left shaft coordinate. Lite uses body
velocities, body angular rates and the geared motor coordinate. The external
names describe the solver coordinates, not the model's physical rotor type.
"""

import numpy as np
import math

import json
from pathlib import Path


def coords():
    names = ["battery.battery.SOC_state", "battery.battery.v_rc"]
    for field in ("phi", "phi_d", "r_rel_a", "v_rel_a"):
        names.extend(f"chassis.cgFreeMotion.{field}[{i}]" for i in range(1, 4))
    for axle in ["fr", "rr"]:
        for side in ["left", "right"]:
            names.extend(
                "chassis." + axle + "AxleDW." + side + q
                for q in (
                    "Tire.slipModel.u",
                    "Tire.slipModel.v",
                    "Tire.wheelModel.hubAxis.phi",
                    "Tire.wheelModel.hubAxis.w",
                    "WishboneUprightLoop.lowerJoint_i.phi",
                    "WishboneUprightLoop.lowerJoint_i.w",
                )
            )
    names.extend(
        [
            "chassis.spaceFrame.torsionalRevolute.phi",
            "chassis.spaceFrame.torsionalRevolute.w",
            "driveline.differential.clutch.phi_rel",
            "driveline.differential.clutch.w_rel",
            "driveline.leftHalfshaft.spatialRotor.phi",
            "driveline.leftHalfshaft.spatialRotor.w",
            "driveline.leftHalfshaft.transport.articulationAngle",
            "driveline.rightHalfshaft.transport.articulationAngle",
            "driverEnvironment.steeringPosition.phi",
            "driverEnvironment.steeringPosition.w",
            "motor.motor.tau_act",
        ]
    )
    return tuple(names)


def order(lite):
    """Return the exact compiler layout and indices for the supported assemblies."""
    names = list(coords())
    if lite:
        core = [
            f"chassis.core.{field}[{i}]"
            for field, n in [("angles", 3), ("omega", 3), ("position", 3), ("q", 4), ("qd", 4), ("velocity", 3)]
            for i in range(1, n + 1)
        ]
        tires = [
            f"chassis.tire{i}.{field}"
            for i in range(1, 5)
            for field in ("slipModel.u", "slipModel.v", "wheelModel.hubAxis.phi", "wheelModel.hubAxis.w")
        ]
        names[2:40] = [*core, *tires, "chassis.torsion.phi_rel", "chassis.torsion.w_rel"]
        corner = [k for i in range(4) for k in (22 + 4 * i, 23 + 4 * i, 24 + 4 * i, 25 + 4 * i, 11 + i, 15 + i)]
        indices = [*range(11), 19, 20, 21, *corner, *range(38, 42)]
    else:
        indices = list(range(42))
    names[42:] = [*names[44:], "motor.rotor.phi", "motor.rotor.w"]
    return tuple(names), np.array([*indices, 47, 48, *range(42, 47)])


def cross(u, v):
    """Three-component cross product in the rotating body frame."""
    a, b, c = u
    x, y, z = v
    return np.array([b * z - c * y, c * x - a * z, a * y - b * x])


def frames(q, d):
    """Body to world rotation, XYZ rate map to body omega and its time derivative."""
    sa, sb, sc = map(math.sin, q)
    ca, cb, cc = map(math.cos, q)
    R = np.array(
        [
            [cb * cc, -cb * sc, sb],
            [sa * sb * cc + ca * sc, -sa * sb * sc + ca * cc, -sa * cb],
            [-ca * sb * cc + sa * sc, ca * sb * sc + sa * cc, ca * cb],
        ]
    )
    E = np.array([[cb * cc, sc, 0], [-cb * sc, cc, 0], [sb, 0, 1]])
    db, dc = d[1:3]
    D = np.array(
        [[-sb * cc * db - cb * sc * dc, cc * dc, 0], [sb * sc * db - cb * cc * dc, -sc * dc, 0], [cb * db, 0, 0]]
    )
    return R, E, D


class System:
    """Expose the transformed DAE to the isolated native study worker."""

    state_names = coords()

    def __init__(self, directory, overrides):
        from native.dae_system import System as Native

        meta = json.loads((Path(directory) / "system.json").read_text())
        s = self.base = Native(directory, overrides={**meta.get("recipe", {}), **overrides})
        self.lite = meta["assembly"] == "LiteDirect"
        expected, self.idx = order(self.lite)
        if s.state_names != expected:
            raise ValueError("Unsupported scalar rotor state layout")
        values = s.read(meta["recipe"])
        if any(not math.isclose(values[k], v, rel_tol=1e-12, abs_tol=1e-12) for k, v in meta["recipe"].items()):
            raise ValueError("Compiled calibration differs from the FMU recipe")
        self.torque_rows = meta.get("torque_rows")
        self.input_names = s.input_names + (("yawHoldingTorque",) if self.torque_rows else ())
        self.gear = math.prod(s.read(["driveline.finalDrive.ratio", "transmission.gear.gear.ratio"]).values())
        self.rev = np.argsort(self.idx)
        self.initial_state, self.initial_derivative = self.unpack(s.initial_state, s.initial_derivative)
        # NativeTrim inspects this view only for algebraic dependencies.
        # At fixed x, xdot and inputs, all transformed states and the four
        # external corner context handles are independent of z.
        self._variables = s._variables.copy()
        for name in (*s.state_names, *(f"chassis.core.context[{i}]" for i in range(1, 5))):
            self._variables[name] = {"variability": "constant"}

    def __getattr__(self, n):
        return getattr(self.base, n)

    def pack(self, x, dx):
        """Apply the chain rule to angular rates and translating body axes."""
        z = x[self.rev]
        dz = dx[self.rev]
        z[47:49] = self.gear * (x[42:44] + 0.5 * x[40:42])
        dz[47:49] = self.gear * (dx[42:44] + 0.5 * dx[40:42])
        if self.lite:
            R, E, D = frames(x[2:5], dx[2:5])
            z[5:8] = E @ x[5:8]
            dz[5:8] = E @ dx[5:8] + D @ x[5:8]
            z[19:22] = R.T @ x[11:14]
            dz[19:22] = R.T @ dx[11:14] - cross(E @ dx[2:5], z[19:22])
        return z, dz

    def unpack(self, z, dz):
        """Recover the solver state and derivative from the compiled coordinates."""
        x = z[self.idx]
        dx = dz[self.idx]
        x[42:44] = z[47:49] / self.gear - 0.5 * x[40:42]
        dx[42:44] = dz[47:49] / self.gear - 0.5 * dx[40:42]
        if self.lite:
            R, E, D = frames(z[2:5], dz[2:5])
            x[5:8] = np.linalg.solve(E, z[5:8])
            dx[5:8] = np.linalg.solve(E, dz[5:8] - D @ x[5:8])
            x[11:14] = R @ z[19:22]
            dx[11:14] = R @ (dz[19:22] + cross(E @ dz[2:5], z[19:22]))
        return x, dx

    def split(self, u):
        if self.torque_rows and u is not None:
            return u[:3]
        return u

    def residual(self, t, x, dx, z, inputs=None):
        r = self.base.residual(t, *self.pack(x, dx), z, self.split(inputs))
        if self.torque_rows and inputs is not None:
            # A world-Z holding torque contributes R.T @ [0,0,M] to
            # externalLoad, subtracted in the three angular momentum equations.
            r[self.torque_rows] -= inputs[3] * frames(x[2:5], dx[2:5])[0][2]
        return r

    def algebraic_jacobian(self, t, x, dx, z, inputs=None):
        return self.base.algebraic_jacobian(t, *self.pack(x, dx), z, self.split(inputs))

    def update_mode(self, t, x, dx, z, inputs=None):
        a, b = self.pack(x, dx)
        reset = self.base.update_mode(t, a, b, z, self.split(inputs))
        # Preserve exact equality across events that did not reset a state.
        return x.copy() if np.array_equal(a, reset) else self.unpack(reset, b)[0]

    def solve_consistent(self, t=0, *, x=None, xdot=None, z=None, inputs=None, **kwargs):
        a, b = self.pack(self.initial_state if x is None else x, self.initial_derivative if xdot is None else xdot)
        if self.torque_rows and inputs is not None and inputs[3]:
            raise ValueError("Nonzero fixture during initialization")
        r = self.base.solve_consistent(t, x=a, xdot=b, z=z, inputs=self.split(inputs), **kwargs)
        r["x"], r["xdot"] = self.unpack(r["x"], r["xdot"])
        return r
