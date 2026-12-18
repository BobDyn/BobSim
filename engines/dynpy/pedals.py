"""Driver pedal boundary for the reduced-order models.

The reduced models integrate wheel torques. A driver, a lap controller or a
recorded log supplies pedals instead. ``PedalMap`` converts between the two with
the same law as ``BobLib.Controllers.VCU``, so one command set
(``steeringAngleCommand``-equivalent roadwheel steer, ``acceleratorPedalCommand``
and ``brakePedalCommand``) can drive DynPy and the BobLib vehicle.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from engines.dynpy.models import ModelInputs


WheelTorques = tuple[float, float, float, float]


@dataclass(frozen=True)
class PedalInputs:
    """Driver and road inputs with pedals in place of wheel torques.

    Parameters
    ----------
    steering_rad : float
        Mean front-wheel heading at nominal ride height, in radians.
    accelerator_pedal : float
        Accelerator pedal position from 0 to 1. Values outside are clipped.
    brake_pedal : float
        Brake pedal position from 0 to 1. Values outside are clipped.
    road_heights_m : tuple[float, float, float, float]
        Road heights in meters, ordered FL, FR, RL, RR.
    road_vertical_speeds_mps : tuple[float, float, float, float]
        Road vertical speeds in meters per second.
    rack_displacement_m : float or None
        Explicit front rack displacement in meters. Overrides steering_rad.
    """

    steering_rad: float = 0.0
    accelerator_pedal: float = 0.0
    brake_pedal: float = 0.0
    road_heights_m: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    road_vertical_speeds_mps: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    rack_displacement_m: float | None = None


@dataclass(frozen=True)
class PedalMap:
    """Pedal-to-wheel-torque law of the vehicle's VCU and friction brakes.

    The accelerator scales the VCU torque limit at the driven axle, through the
    ratio of the active gear. The motor, power and speed limits then saturate
    that demand, so a full pedal does not always give the full-scale torque. The brake pedal scales the mechanical
    brake torque limit, split by the front brake bias. Regenerative braking is
    off, as in the BobLib default VCU.

    Attributes
    ----------
    full_scale_drive_torque_nm : float
        Driven-axle torque demand at a full accelerator pedal, in first gear.
    brake_torque_limit_nm : float
        Total wheel brake torque at a full brake pedal.
    drive_distribution_front : float
        Front fraction of drive torque.
    brake_distribution_front : float
        Front fraction of brake torque.
    wheel_radius_m : tuple[float, float, float, float]
        Wheel radii, ordered FL, FR, RL, RR.
    peak_drive_force_n : float
        Tractive force limit from motor and VCU torque.
    peak_drive_power_w : float
        Motoring power limit.
    maximum_drive_speed_mps : float
        Vehicle speed above which the motor gives no drive torque.
    drive_envelope : object or None
        Optional scheduled-gear tractive limit with ``force(speed)``,
        ``ratio(speed)`` and ``ratios``. Its first ratio is first gear.
    """

    full_scale_drive_torque_nm: float
    brake_torque_limit_nm: float
    drive_distribution_front: float
    brake_distribution_front: float
    wheel_radius_m: tuple[float, float, float, float]
    peak_drive_force_n: float
    peak_drive_power_w: float
    maximum_drive_speed_mps: float
    drive_envelope: Any = None

    @classmethod
    def from_parameters(cls, parameters: Any) -> "PedalMap":
        """## Pedal Map From Vehicle Parameters

        Parameters
        ----------
        parameters : ReducedVehicleParameters
            Projected vehicle with powertrain and brake calibration.

        Returns
        -------
        PedalMap
            Pedal law for that vehicle.

        Raises
        ------
        ValueError
            If the vehicle has no finite pedal calibration.
        """
        radii = tuple(float(value) for value in parameters.wheel_radius_m)
        full_scale = float(parameters.pedal_drive_force_n) * _driven_radius(
            radii, float(parameters.drive_distribution_front)
        )
        brake = float(parameters.brake_torque_limit_nm)
        if not (math.isfinite(full_scale) and full_scale > 0.0):
            raise ValueError(
                "Pedal inputs need powertrain.pVCU.tau_max and powertrain.pDriveline.finalDriveRatio."
            )
        if not (math.isfinite(brake) and brake > 0.0):
            raise ValueError("Pedal inputs need a finite positive mechanical brake torque limit.")
        return cls(
            full_scale_drive_torque_nm=full_scale,
            brake_torque_limit_nm=brake,
            drive_distribution_front=float(parameters.drive_distribution_front),
            brake_distribution_front=float(parameters.brake_distribution_front),
            wheel_radius_m=radii,  # type: ignore[arg-type]
            peak_drive_force_n=float(parameters.peak_drive_force_n),
            peak_drive_power_w=float(parameters.peak_drive_power_w),
            maximum_drive_speed_mps=float(parameters.maximum_drive_speed_mps),
            drive_envelope=getattr(parameters, "drive_envelope", None),
        )

    @property
    def _driven_radius_m(self) -> float:
        return _driven_radius(self.wheel_radius_m, self.drive_distribution_front)

    def full_scale_drive_torque_at_nm(self, speed_mps: float) -> float:
        """## Full-Pedal Axle Torque Demand In The Active Gear

        Parameters
        ----------
        speed_mps : float
            Vehicle speed in meters per second. It selects the gear.

        Returns
        -------
        float
            Driven-axle torque demand at a full accelerator pedal, in newton meters.
        """
        if self.drive_envelope is None:
            return self.full_scale_drive_torque_nm
        envelope = self.drive_envelope
        return self.full_scale_drive_torque_nm * envelope.ratio(speed_mps) / envelope.ratios[0]

    def drive_force_limit_n(self, speed_mps: float) -> float:
        """## Available Tractive Force

        Parameters
        ----------
        speed_mps : float
            Vehicle speed in meters per second.

        Returns
        -------
        float
            Largest drive force the powertrain gives at that speed, in newtons.
        """
        if speed_mps > self.maximum_drive_speed_mps:
            return 0.0
        limit = min(self.peak_drive_force_n, self.peak_drive_power_w / max(speed_mps, 1.0))
        if self.drive_envelope is not None:
            limit = min(limit, self.drive_envelope.force(speed_mps))
        return float(limit)

    def wheel_torques_nm(self, accelerator_pedal: float, brake_pedal: float, speed_mps: float) -> WheelTorques:
        """## Wheel Torques From Pedals

        Parameters
        ----------
        accelerator_pedal : float
            Accelerator pedal position. Clipped to 0 to 1.
        brake_pedal : float
            Brake pedal position. Clipped to 0 to 1.
        speed_mps : float
            Vehicle speed in meters per second, for the drive limits.

        Returns
        -------
        tuple[float, float, float, float]
            Applied wheel torques in newton meters, ordered FL, FR, RL, RR.
        """
        accelerator = _clip_pedal(accelerator_pedal, "accelerator_pedal")
        brake = _clip_pedal(brake_pedal, "brake_pedal")
        drive = min(
            accelerator * self.full_scale_drive_torque_at_nm(speed_mps),
            self.drive_force_limit_n(speed_mps) * self._driven_radius_m,
        )
        braking = brake * self.brake_torque_limit_nm
        torques = drive * _axle_split(self.drive_distribution_front) - braking * _axle_split(
            self.brake_distribution_front
        )
        return (float(torques[0]), float(torques[1]), float(torques[2]), float(torques[3]))

    def model_inputs(self, pedals: PedalInputs, speed_mps: float) -> ModelInputs:
        """## Model Inputs From Pedal Inputs

        Parameters
        ----------
        pedals : PedalInputs
            Driver and road inputs.
        speed_mps : float
            Vehicle speed in meters per second.

        Returns
        -------
        ModelInputs
            The same inputs with pedals resolved to wheel torques.
        """
        return ModelInputs(
            steering_rad=pedals.steering_rad,
            wheel_torques_nm=self.wheel_torques_nm(pedals.accelerator_pedal, pedals.brake_pedal, speed_mps),
            road_heights_m=pedals.road_heights_m,
            road_vertical_speeds_mps=pedals.road_vertical_speeds_mps,
            rack_displacement_m=pedals.rack_displacement_m,
        )

    def pedals_for_force(self, force_n: float, speed_mps: float) -> tuple[float, float]:
        """## Pedals For A Longitudinal Force Request

        A request above the pedal range returns a pedal above 1. The forward
        map clips it, so the caller sees the saturation.

        Parameters
        ----------
        force_n : float
            Requested total tire force in newtons. Negative brakes.
        speed_mps : float
            Vehicle speed in meters per second. It selects the gear.

        Returns
        -------
        tuple[float, float]
            Accelerator and brake pedal positions.
        """
        if not math.isfinite(force_n):
            raise ValueError("Requested force must be finite.")
        if force_n >= 0.0:
            return force_n * self._driven_radius_m / self.full_scale_drive_torque_at_nm(speed_mps), 0.0
        front = self.brake_distribution_front
        radii = self.wheel_radius_m
        force_per_torque = front / (0.5 * (radii[0] + radii[1])) + (1.0 - front) / (0.5 * (radii[2] + radii[3]))
        return 0.0, -force_n / force_per_torque / self.brake_torque_limit_nm

    def pedals_for_wheel_torques(self, wheel_torques_nm: Any, speed_mps: float) -> tuple[float, float]:
        """## Pedals For A Trim's Wheel Torques

        QSS trims solve for one total wheel torque. This returns the pedal
        positions that request the same total.

        Parameters
        ----------
        wheel_torques_nm : array-like
            Four wheel torques in newton meters.
        speed_mps : float
            Vehicle speed in meters per second. It selects the gear.

        Returns
        -------
        tuple[float, float]
            Accelerator and brake pedal positions.
        """
        total = float(np.sum(np.asarray(wheel_torques_nm, dtype=float)))
        if not math.isfinite(total):
            raise ValueError("Wheel torques must be finite.")
        if total >= 0.0:
            return total / self.full_scale_drive_torque_at_nm(speed_mps), 0.0
        return 0.0, -total / self.brake_torque_limit_nm


def _axle_split(front_fraction: float) -> np.ndarray:
    return np.array([front_fraction, front_fraction, 1.0 - front_fraction, 1.0 - front_fraction]) / 2.0


def _driven_radius(radii: tuple[float, ...], front_fraction: float) -> float:
    front = 0.5 * (radii[0] + radii[1])
    rear = 0.5 * (radii[2] + radii[3])
    return 1.0 / (front_fraction / front + (1.0 - front_fraction) / rear)


def _clip_pedal(value: float, name: str) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")
    return min(1.0, max(0.0, float(value)))
