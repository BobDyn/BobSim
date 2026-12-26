"""Vehicle data for the analytic envelope projections."""

from __future__ import annotations

from dataclasses import dataclass

from bobsim.vehicle.powertrain import DriveEnvelope


@dataclass(frozen=True)
class GGVVehicleParams:
    mass: float  # kg
    wheelbase: float  # m
    track_front: float  # m
    track_rear: float  # m
    cg_height: float  # m

    front_static_frac: float  # fraction of static weight on front axle

    # Front share of lateral load transfer.
    lltd: float

    rho: float = 1.225  # kg/m^3
    cl_a: float = 0.0  # downforce coefficient times area, positive number
    cd_a: float = 0.0  # drag coefficient times area
    aero_balance_front: float = 0.50  # fraction of downforce on front axle

    # Force caps are optional actuator limits. inf leaves the tire as the limit.
    max_drive_power: float = 80_000.0  # W
    max_drive_force: float = float("inf")  # N
    max_drive_speed: float = float("inf")  # m/s, motor rpm through gearing
    max_brake_force: float = float("inf")  # N
    drive_distribution_front: float = 0.0  # 0 for RWD, 1 for FWD, 0.5 for AWD
    brake_distribution_front: float = 0.84

    fz_ref: float = 654.0  # N, FNOMIN
    fz_min_valid: float = 100.0  # N, FZMIN
    fz_max_valid: float = 1091.0  # N, FZMAX

    # mu_x ~= PDX1 + PDX2 * dfz
    pdx1: float = 2.597991
    pdx2: float = -0.618826

    # mu_y ~= abs(PDY1 + PDY2 * dfz). PDY1 is negative by tire sign convention.
    pdy1: float = -2.40275
    pdy2: float = 0.343535

    # Floor for extrapolated loads.
    mu_min: float = 0.8
    drive_envelope: DriveEnvelope | None = None

    def drive_force_at(self, speed: float) -> float:
        """Apply speed, gearing and torque limits before checking wheel power."""
        if speed > self.max_drive_speed:
            return 0.0
        if self.drive_envelope is None:
            return self.max_drive_force
        return min(self.max_drive_force, self.drive_envelope.force(speed))


@dataclass(frozen=True)
class YMDVehicleParams:
    mass: float  # kg
    wheelbase: float  # m
    track_front: float  # m
    track_rear: float  # m
    cg_height: float  # m

    front_static_frac: float  # fraction of static weight on front axle

    # Front share of lateral load transfer.
    lltd: float

    # delta_roadwheel = delta_hwa / steering_ratio
    steering_ratio: float = 1.0

    rho: float = 1.225  # kg/m^3
    cl_a: float = 0.0  # downforce coefficient times area, positive
    cd_a: float = 0.0  # drag coefficient times area
    aero_balance_front: float = 0.50

    fz_ref: float = 654.0
    fz_min_valid: float = 100.0
    fz_max_valid: float = 1091.0

    # mu_y ~= abs(PDY1 + PDY2 * dfz)
    pdy1: float = -2.40275
    pdy2: float = 0.343535

    # C_alpha ~= abs(PKY1) * Fz0 * sin(2 atan(Fz / (PKY2 * Fz0)))
    pky1: float = -53.2421
    pky2: float = 2.38205

    # Floor for extrapolated loads.
    mu_min: float = 0.8
