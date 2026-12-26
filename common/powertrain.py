"""Gear schedules and the quasi-static tractive effort available in each gear."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Any


def _number(value: Any, field: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{field} requires finite nonnegative numbers")
    return float(value)


def _vector(values: Any, field: str) -> tuple[float, ...]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{field} requires a list")
    return tuple(_number(v, field) for v in values)


def _increasing(values: Sequence[float]) -> bool:
    return all(a < b for a, b in zip(values, values[1:]))


def motor_curve(motor: Mapping[str, Any]) -> tuple[tuple[float, float], ...]:
    """Validate supplied rows even when the table is present as a disabled calibration."""
    enabled = motor.get("useTorqueTable", False)
    if not isinstance(enabled, bool):
        raise ValueError("useTorqueTable requires a boolean")
    if "torqueTable" not in motor and not enabled:
        return ()
    rows = motor.get("torqueTable")
    if not isinstance(rows, (list, tuple)) or len(rows) < 2:
        raise ValueError("torqueTable requires at least two [rpm, torque_Nm] pairs")
    curve = []
    for row in rows:
        pair = _vector(row, "torqueTable")
        if len(pair) != 2:
            raise ValueError("torqueTable rows contain rpm and torque in Nm")
        curve.append((pair[0], pair[1]))
    if not _increasing([x for x, _ in curve]):
        raise ValueError("torqueTable speeds must increase strictly")
    return tuple(curve) if enabled else ()


def gear_schedule(vehicle: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve the optional gearbox upstream of the existing fixed reduction."""
    powertrain = vehicle.get("powertrain", {})
    if not isinstance(powertrain, Mapping) or "pTransmission" not in powertrain:
        return {}
    spec = powertrain["pTransmission"]
    fields = {"gearRatios", "upshiftSpeeds", "downshiftSpeeds", "initialGear", "nGears", "shiftTime"}
    if not isinstance(spec, Mapping) or set(spec) - fields:
        raise ValueError("Invalid pTransmission fields. The driven wheel supplies the rolling radius.")
    ratios = _vector(spec.get("gearRatios"), "gearRatios")
    n = len(ratios)
    if n < 2 or ratios[-1] <= 0 or not _increasing(ratios[::-1]):
        raise ValueError("gearRatios requires two or more decreasing positive ratios")
    if type(spec.get("nGears", n)) is not int or spec.get("nGears", n) != n:
        raise ValueError("nGears must equal the length of gearRatios")
    up = _vector(spec.get("upshiftSpeeds"), "upshiftSpeeds")
    down = _vector(spec.get("downshiftSpeeds"), "downshiftSpeeds")
    if len(up) != n - 1 or len(down) != n - 1 or not _increasing(up) or not _increasing(down):
        raise ValueError("Each shift speed list requires one increasing value per gear boundary")
    if any(lo >= hi for lo, hi in zip(down, up)):
        raise ValueError("Each downshift speed must be below its upshift speed")
    initial = spec.get("initialGear", 1)
    if type(initial) is not int or not 1 <= initial <= n:
        raise ValueError("initialGear is outside the schedule")
    shift = _number(spec.get("shiftTime", 0.1), "shiftTime")
    radius = _number(vehicle["rear"]["wheel"]["radius_m"], "rear wheel radius")
    reduction = _number(powertrain["pDriveline"]["finalDriveRatio"], "finalDriveRatio")
    if min(shift, radius, reduction) <= 0:
        raise ValueError("shiftTime, rear wheel radius and finalDriveRatio must be positive")
    return dict(nGears=n, gearRatios=ratios, upshiftSpeeds=up, downshiftSpeeds=down,
                initialGear=initial, shiftTime=shift, wheelRadius=radius)


@dataclass(frozen=True)
class DriveEnvelope:
    """Best available gear at a given road speed, before the separate power limit."""

    curve: tuple[tuple[float, float], ...]
    ratios: tuple[float, ...]
    radius_m: float
    peak_nm: float
    max_rpm: float

    def torque(self, rpm: float) -> float:
        if rpm > self.max_rpm:
            return 0.0
        if not self.curve:
            return self.peak_nm
        if rpm <= self.curve[0][0]:
            return min(self.peak_nm, self.curve[0][1])
        for (x, y), (u, v) in zip(self.curve, self.curve[1:]):
            if rpm <= u:
                return min(self.peak_nm, y + (v - y) * (rpm - x) / (u - x))
        return min(self.peak_nm, self.curve[-1][1])

    def force(self, speed: float) -> float:
        rpm = abs(speed) * 30 / (math.pi * self.radius_m)
        return max(self.torque(rpm * ratio) * ratio / self.radius_m for ratio in self.ratios)

    def ratio(self, speed: float) -> float:
        """Ratio of the gear that gives ``force(speed)``. The lowest gear wins a tie."""
        rpm = abs(speed) * 30 / (math.pi * self.radius_m)
        return max(self.ratios, key=lambda ratio: self.torque(rpm * ratio) * ratio)


# Default of BobLib.Records.VehicleRecord.Controllers.VCURecord.mechanicalBrakeTorqueLimit.
DEFAULT_BRAKE_TORQUE_LIMIT_NM = 1500.0


@dataclass(frozen=True)
class PowertrainLimits:
    """Peak and continuous contact-patch limits projected from the EV driveline."""

    peak_power_w: float
    continuous_power_w: float
    hardware_peak_power_w: float
    controller_power_limit_w: float
    peak_motor_torque_nm: float
    continuous_motor_torque_nm: float
    final_drive_ratio: float
    peak_drive_force_n: float
    continuous_drive_force_n: float
    maximum_vehicle_speed_mps: float
    drive_envelope: DriveEnvelope | None = None
    # Tractive force that a full accelerator pedal requests before motor limits.
    pedal_drive_force_n: float = math.inf
    # Total wheel brake torque that a full brake pedal requests.
    brake_torque_limit_nm: float = DEFAULT_BRAKE_TORQUE_LIMIT_NM


def project_powertrain_limits(
    data: Mapping[str, Any],
    *,
    driven_wheel_radius_m: float,
) -> PowertrainLimits:
    """Project motor, inverter, VCU, gearing, and rpm limits to the road."""

    powertrain = data.get("powertrain")
    if not isinstance(powertrain, Mapping):
        return PowertrainLimits(
            peak_power_w=math.inf,
            continuous_power_w=math.inf,
            hardware_peak_power_w=math.inf,
            controller_power_limit_w=math.inf,
            peak_motor_torque_nm=math.inf,
            continuous_motor_torque_nm=math.inf,
            final_drive_ratio=1.0,
            peak_drive_force_n=math.inf,
            continuous_drive_force_n=math.inf,
            maximum_vehicle_speed_mps=math.inf,
        )
    motor = powertrain["pMotor"]
    inverter = powertrain["pInverter"]
    vcu = powertrain["pVCU"]
    driveline = powertrain["pDriveline"]
    ratio = abs(float(driveline["finalDriveRatio"]))
    radius = float(driven_wheel_radius_m)
    if ratio <= 0.0 or radius <= 0.0:
        raise ValueError("Powertrain projection requires positive gearing and wheel radius.")

    brake_torque_limit = float(vcu.get("mechanicalBrakeTorqueLimit", DEFAULT_BRAKE_TORQUE_LIMIT_NM))
    if not (math.isfinite(brake_torque_limit) and brake_torque_limit > 0.0):
        raise ValueError("powertrain.pVCU.mechanicalBrakeTorqueLimit must be finite and positive.")
    peak_torque = min(float(motor["T_peak"]), float(vcu["tau_max"]))
    continuous_torque = min(float(motor["T_cont"]), float(vcu["tau_max"]))
    hardware_peak_power = min(
        float(motor["P_mech_peak"]),
        float(inverter["P_max_mot"]),
    )
    controller_power_limit = float(vcu.get("P_max_mot", math.inf))
    peak_power = min(hardware_peak_power, controller_power_limit)
    continuous_power = min(
        float(motor["P_cont_low"]),
        float(motor["P_cont_high"]),
        float(inverter["P_max_mot"]),
        controller_power_limit,
    )
    maximum_motor_speed_radps = (
        float(motor["rpm_max_peak"]) * 2.0 * math.pi / 60.0
    )
    schedule = gear_schedule(data)
    curve = motor_curve(motor)
    ratios = tuple(ratio * gear for gear in schedule.get("gearRatios", (1.0,)))
    envelope = None
    if schedule or curve:
        peak_torque = min(peak_torque, float(motor["I_peak_2min"]) * float(motor["Kt_Nm_per_A"]))
        envelope = DriveEnvelope(curve, ratios, radius, peak_torque, float(motor["rpm_max_peak"]))
    return PowertrainLimits(
        drive_envelope=envelope,
        peak_power_w=peak_power,
        continuous_power_w=continuous_power,
        hardware_peak_power_w=hardware_peak_power,
        controller_power_limit_w=controller_power_limit,
        peak_motor_torque_nm=peak_torque,
        continuous_motor_torque_nm=continuous_torque,
        final_drive_ratio=ratio,
        peak_drive_force_n=peak_torque * ratios[0] / radius,
        pedal_drive_force_n=float(vcu["tau_max"]) * ratios[0] / radius,
        brake_torque_limit_nm=brake_torque_limit,
        continuous_drive_force_n=continuous_torque * ratios[0] / radius,
        maximum_vehicle_speed_mps=maximum_motor_speed_radps * radius / ratios[-1],
    )
