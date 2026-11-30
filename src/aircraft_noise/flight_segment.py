import dataclasses
import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from aircraft_noise.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.corrections import (
    compute_noise_fractions,
    compute_scaled_distance,
    duration_correction_for_SEL,
    lateral_attenuation,
    lateral_directivity_correction,
    resolve_impedance_adjustment,
    start_of_roll_correction,
)
from aircraft_noise.geometry import Point3D, Points3D, Segment3D
from aircraft_noise.meteo import MeteoConditions
from aircraft_noise.npd import get_segment_power_setting, npd_levels
from aircraft_noise.units import Distance, DistanceArray, Speed, SpeedArray


@dataclass
class GeometrySituation:
    """
    Geometry of a segment seen from receivers (Doc 29 5th ed. Vol 2 §4.4 and §4.5): one
    value per receiver, angles in degrees; length, ground roll, γ and ε belong to the segment.
    """

    segment_length: Distance
    is_ground_roll: bool

    projected_height_Sp: DistanceArray  # z of Sp, the receiver projected on the segment line
    distance_to_start_d1: DistanceArray  # d1
    distance_to_end_d2: DistanceArray  # d2
    distance_to_Sp_dp: DistanceArray  # dp
    shortest_distance_ds: DistanceArray  # ds
    relative_position_q: DistanceArray  # q

    lateral_displacement_l_lmax: DistanceArray  # l for Lmax
    lateral_displacement_l_sel: DistanceArray  # l for SEL

    elevation_angle_beta_lmax: np.ndarray  # beta for Lmax
    elevation_angle_beta_sel: np.ndarray  # beta for SEL

    depression_angle_phi: np.ndarray  # phi
    climb_angle_gamma: float  # gamma
    bank_angle_epsilon: float  # epsilon


@dataclass
class SegmentResults:
    """
    The segment results of Doc 29 5th ed. Vol 3 Part 1 Table B-2: one value per receiver,
    arrays from ``FlightSegment.noise_results``, floats from ``get_noise_results``.
    """

    segment_start_x: float
    segment_start_y: float
    segment_start_z: float
    segment_end_x: float
    segment_end_y: float
    segment_end_z: float
    segment_length: Distance
    slant_distance: DistanceArray | Distance
    distance_d1: DistanceArray | Distance
    distance_d2: DistanceArray | Distance
    distance_q: DistanceArray | Distance
    lateral_displacement: DistanceArray | Distance
    npd_interpolation_distance: DistanceArray | Distance
    npd_interpolation_thrust: np.ndarray | float
    angle_beta: np.ndarray | float
    angle_gamma: float
    angle_phi: np.ndarray | float
    bank_angle: float
    engine_install_correction: np.ndarray | float
    lateral_attenuation: np.ndarray | float
    baseline_SEL: np.ndarray | float
    speed_correction: np.ndarray | float
    Lmax_noise_fraction: np.ndarray | float
    noise_fraction: np.ndarray | float
    start_of_roll_correction: np.ndarray | float
    acoustic_impedance_adjustment: float
    segment_SEL: np.ndarray | float
    segment_Lmax: np.ndarray | float
    substitution_adjustment: float = 0.0
    """EASA substitution correction of the ANP proxy (dB), included in segment_SEL and segment_Lmax"""

    def receiver(self, i: int) -> "SegmentResults":
        """The results at receiver ``i``: distances as ``Distance``, the rest as floats."""
        return dataclasses.replace(self, **{
            f.name: Distance(value[i]) if isinstance(value, DistanceArray) else float(value[i])
            for f in dataclasses.fields(self)
            if isinstance(value := getattr(self, f.name), np.ndarray)
        })

    def to_dict(self) -> dict:
        return {
            "segment_start_x(ft)": Distance(self.segment_start_x).to_feet(),
            "segment_start_y(ft)": Distance(self.segment_start_y).to_feet(),
            "segment_start_z(ft)": Distance(self.segment_start_z).to_feet(),
            "segment_end_x(ft)": Distance(self.segment_end_x).to_feet(),
            "segment_end_y(ft)": Distance(self.segment_end_y).to_feet(),
            "segment_end_z(ft)": Distance(self.segment_end_z).to_feet(),
            "segment_length(ft)": Distance(self.segment_length).to_feet(),
            "slant_distance(ft)": Distance(self.slant_distance).to_feet(),
            "distance_d1(ft)": Distance(self.distance_d1).to_feet(),
            "distance_d2(ft)": Distance(self.distance_d2).to_feet(),
            "distance_q(ft)": Distance(self.distance_q).to_feet(),
            "lateral_displacement(ft)": Distance(self.lateral_displacement).to_feet(),
            "NPD_interpolation_distance(ft)": Distance(self.npd_interpolation_distance).to_feet(),
            "NPD_interpolation_thrust(lb/e)": self.npd_interpolation_thrust,
            "angle_beta(°)": self.angle_beta,
            "angle_gamma(°)": self.angle_gamma,
            "angle_phi(°)": self.angle_phi,
            "bank_angle(°)": self.bank_angle,
            "engine_Install_correction(dB)": self.engine_install_correction,
            "lateral_attenuation(dB)": self.lateral_attenuation,
            "baseline_SEL(dB)": self.baseline_SEL,
            "speed_corr(dB)": self.speed_correction,
            "Lmax_noise_fraction": self.Lmax_noise_fraction,
            "noise_fraction": self.noise_fraction,
            "start_of_roll_correction(dB)": self.start_of_roll_correction,
            "acoustic_impedance_adjustment(dB)": self.acoustic_impedance_adjustment,
            "segment_SEL(dB)": self.segment_SEL,
            "segment_Lmax(dB)": self.segment_Lmax,
        }

GROUND_ROLL_HEIGHT_M = 5.0
"""
Segments whose two end points are at or below this height (m above the ground plane)
are runway ground roll. Ground nodes are at 1 m (Doc 29 5th ed. Vol 2 §3.5).
"""


class FlightSegment:
    def __init__(
        self,
        geom: Segment3D,
        start_speed: Speed,
        end_speed: Speed,
        start_power_setting: float,
        end_power_setting: float,
        start_bank_angle: float,
        end_bank_angle: float,
        operation_type: Literal["A", "D"],
        level_adjustment_db: float = 0.0,
    ):
        self.geom = geom
        self.start_speed = start_speed
        self.end_speed = end_speed
        self.start_power_setting = start_power_setting
        self.end_power_setting = end_power_setting
        # bank angle is positive for left turn and negative for right turn
        self.start_bank_angle = start_bank_angle
        self.end_bank_angle = end_bank_angle
        self.operation_type = operation_type
        """``"A"`` or ``"D"``: the operation type of the movement this segment belongs to (a radar flight sets it per segment)."""
        self.level_adjustment_db = level_adjustment_db
        """EASA substitution correction (dB) of the ANP proxy for this operation type, added to every level"""

    def get_bank_angle(self) -> float:
        """
        Bank angle ε of the segment: the average of its end values, i.e. the mid-segment
        value of a bank varying linearly, as in the turn transitions of Doc 29 5th ed. Vol 2
        Appendix B (footnote 37). The text does not specify it (§3.3.3, §4.5.2).
        """
        return 0.5 * (self.start_bank_angle + self.end_bank_angle)

    def is_ground_roll(self) -> bool:
        """Runway segment, part of a take-off or landing ground roll (Doc 29 5th ed., Vol 2 §4.5.1)."""
        return self.geom.start.z <= GROUND_ROLL_HEIGHT_M and self.geom.end.z <= GROUND_ROLL_HEIGHT_M

    def get_geometry_situation(self, receivers: Points3D) -> GeometrySituation:
        """Geometry of the segment seen from the receivers."""
        x, y, z = receivers.x, receivers.y, receivers.z
        start, end = self.geom.start, self.geom.end
        dx, dy, dz = self.geom.dx, self.geom.dy, self.geom.dz
        horizontal_length_sq = dx * dx + dy * dy
        if horizontal_length_sq == 0.0:
            raise ValueError("Vertical segment: no ground projection.")
        segment_length = Distance(self.geom.length())
        is_ground_roll = self.is_ground_roll()

        # Sp: projection on the segment line; C: projection on the ground track line
        rx, ry, rz = x - start.x, y - start.y, z - start.z
        relative_position = (rx * dx + ry * dy + rz * dz) / (segment_length * segment_length)
        projected_height_Sp = start.z + relative_position * dz
        ground_position = (rx * dx + ry * dy) / horizontal_length_sq
        distance_to_Sp_dp = np.sqrt(
            (rx - relative_position * dx) ** 2 + (ry - relative_position * dy) ** 2 + (z - projected_height_Sp) ** 2
        )
        distance_to_C_l = np.hypot(rx - ground_position * dx, ry - ground_position * dy)

        climb_angle_gamma = math.degrees(math.atan2(dz, math.hypot(dx, dy)))
        relative_position_q = relative_position * segment_length

        distance_to_start_2d_OC1 = np.hypot(rx, ry)
        distance_to_start_d1 = np.hypot(distance_to_start_2d_OC1, rz)
        distance_to_end_2d_OC2 = np.hypot(x - end.x, y - end.y)
        distance_to_end_d2 = np.hypot(distance_to_end_2d_OC2, z - end.z)

        # Doc 29 Vol 2 §4.5 footnote 19: the elevation angle is defined by the aircraft height
        # above the observation point and the slant distance; a receiver above the aircraft
        # gets zero height, hence a zero angle (footnote 10).
        start_height = np.maximum(start.z - z, 0.0)
        end_height = np.maximum(end.z - z, 0.0)
        elevation_angle_to_start_beta1 = np.degrees(np.arcsin(start_height / distance_to_start_d1))
        elevation_angle_to_end_beta2 = np.degrees(np.arcsin(end_height / distance_to_end_d2))
        above = projected_height_Sp > z
        cos_betap = np.divide(distance_to_C_l, distance_to_Sp_dp, out=np.ones_like(distance_to_C_l), where=above)
        elevation_angle_to_Sp_betap = np.where(above, np.degrees(np.arccos(np.minimum(cos_betap, 1.0))), 0.0)

        # behind or ahead of the segment: Lmax from the nearest end point; SEL from the height of
        # that end point along the segment line (90° for a receiver on the ground track line)
        behind = relative_position_q < 0.0
        ahead = relative_position_q > segment_length
        end_point_height = np.where(behind, start_height, end_height) / math.cos(math.radians(abs(climb_angle_gamma)))
        beta_outside = np.where(
            distance_to_C_l == 0.0, 90.0, np.degrees(np.arctan2(end_point_height, distance_to_C_l))
        )

        shortest_distance_ds = np.select([behind, ahead], [distance_to_start_d1, distance_to_end_d2], distance_to_Sp_dp)
        lateral_displacement_l_lmax = np.select(
            [behind, ahead], [distance_to_start_2d_OC1, distance_to_end_2d_OC2], distance_to_C_l
        )
        elevation_angle_beta_lmax = np.select(
            [behind, ahead], [elevation_angle_to_start_beta1, elevation_angle_to_end_beta2], elevation_angle_to_Sp_betap
        )
        elevation_angle_beta_sel = np.where(behind | ahead, beta_outside, elevation_angle_to_Sp_betap)

        # Doc 29 §4.5.2: φ = β ± ε, plus for observers to starboard (right of the flight direction);
        # zero when Sp is below the receiver
        bank_angle_epsilon = self.get_bank_angle()
        starboard = np.where(dx * ry - dy * rx < 0.0, 1.0, -1.0)
        depression_angle_phi = np.where(
            projected_height_Sp < z, 0.0, elevation_angle_to_Sp_betap + starboard * bank_angle_epsilon
        )

        return GeometrySituation(
            segment_length=segment_length,
            is_ground_roll=is_ground_roll,
            projected_height_Sp=DistanceArray(projected_height_Sp),
            distance_to_start_d1=DistanceArray(distance_to_start_d1),
            distance_to_end_d2=DistanceArray(distance_to_end_d2),
            distance_to_Sp_dp=DistanceArray(distance_to_Sp_dp),
            shortest_distance_ds=DistanceArray(shortest_distance_ds),
            relative_position_q=DistanceArray(relative_position_q),
            lateral_displacement_l_lmax=DistanceArray(lateral_displacement_l_lmax),
            lateral_displacement_l_sel=DistanceArray(distance_to_C_l),
            elevation_angle_beta_lmax=elevation_angle_beta_lmax,
            elevation_angle_beta_sel=elevation_angle_beta_sel,
            depression_angle_phi=depression_angle_phi,
            climb_angle_gamma=climb_angle_gamma,
            bank_angle_epsilon=bank_angle_epsilon,
        )

    def get_noise_results(
        self,
        observer: Point3D,
        ac: ANP_Aircraft,
        anp: ANP_Database,
        meteo: MeteoConditions,
    ) -> SegmentResults:
        """``noise_results`` at one receiver, as floats (one row of Doc 29 5th ed. Vol 3 Table B-2)."""
        receivers = Points3D(np.array([observer.x]), np.array([observer.y]), np.array([observer.z]))
        return self.noise_results(receivers, ac, anp, meteo).receiver(0)

    def noise_results(
        self,
        receivers: Points3D,
        ac: ANP_Aircraft,
        anp: ANP_Database,
        meteo: MeteoConditions,
    ) -> SegmentResults:
        """Segment SEL and LAmax at each receiver, with every term of Doc 29 5th ed. Vol 3 Table B-2."""
        operation_type = self.operation_type
        situation = self.get_geometry_situation(receivers)

        segment_length = situation.segment_length
        q = situation.relative_position_q

        # for exposure level metrics where observer locations are behind ground segments during
        # the takeoff roll and ahead of ground segments during the landing roll, β, ℓ and the NPD
        # distance become those of maximum level metrics
        if situation.is_ground_roll and operation_type == "D":
            special = q < 0.0
        elif situation.is_ground_roll and operation_type == "A":
            special = q > segment_length
        else:
            special = np.zeros(q.shape, dtype=bool)
        lateral_displacement_sel = DistanceArray(np.where(
            special, situation.lateral_displacement_l_lmax, situation.lateral_displacement_l_sel
        ))
        beta_sel = np.where(special, situation.elevation_angle_beta_lmax, situation.elevation_angle_beta_sel)

        lateral_attenuation_lmax = lateral_attenuation(
            situation.elevation_angle_beta_lmax, situation.lateral_displacement_l_lmax
        )
        lateral_attenuation_sel = lateral_attenuation(beta_sel, lateral_displacement_sel)

        npd_interpolation_power_setting = get_segment_power_setting(
            self.start_power_setting, self.end_power_setting, q, segment_length
        )

        # Behind a take-off ground-roll segment the level is computed for a reference point beside the
        # segment start at the same distance d_SOR (Doc 29 5th ed., Vol 2 §4.5.7): φ is that point's
        # elevation angle β1 (ε = 0 on the ground). Ahead of a landing ground-roll segment, φ = β2 as in
        # the Vol 3 B-2 reference results (§4.5.5 only states β and ℓ for this case).
        depression_angle_phi = np.where(special, situation.elevation_angle_beta_lmax, situation.depression_angle_phi)
        lateral_directivity_correction_value = lateral_directivity_correction(ac, depression_angle_phi)

        target_distance_sel = DistanceArray(np.where(special, situation.shortest_distance_ds, situation.distance_to_Sp_dp))

        def npd(noise_type: Literal["SEL", "LAmax"], distance: DistanceArray) -> np.ndarray:
            return npd_levels(anp, ac.aircraft_id, noise_type, operation_type, npd_interpolation_power_setting, distance)

        baseline_SEL = npd("SEL", target_distance_sel)
        baseline_LAmax = npd("LAmax", situation.shortest_distance_ds)
        delta_F_base_LAmax = npd("LAmax", situation.distance_to_Sp_dp)

        speed_correction = duration_correction_for_SEL(self.interpolate_speed(q))

        noise_fraction_q = DistanceArray(np.where(special, np.clip(q, 0.0, segment_length), q))
        noise_fraction_lmax = np.where(special, baseline_LAmax, delta_F_base_LAmax)
        scaled_distance = compute_scaled_distance(baseline_SEL, noise_fraction_lmax)
        deltaF_sel = compute_noise_fractions(noise_fraction_q, segment_length, scaled_distance)

        if operation_type == "D" and situation.is_ground_roll:
            deltaSOR = start_of_roll_correction(ac, q, situation.distance_to_start_d1)  # zero for q >= 0
        else:
            deltaSOR = np.zeros(q.shape)

        delta_impedance = resolve_impedance_adjustment(meteo=meteo)

        segment_SEL = (
            baseline_SEL
            + speed_correction
            + lateral_directivity_correction_value
            - lateral_attenuation_sel
            + delta_impedance
            + deltaSOR
            + deltaF_sel
            + self.level_adjustment_db
        )

        segment_Lmax = (
            baseline_LAmax
            + lateral_directivity_correction_value
            - lateral_attenuation_lmax
            + delta_impedance
            + deltaSOR
            + self.level_adjustment_db
        )

        return SegmentResults(
            segment_start_x=self.geom.start.x,
            segment_start_y=self.geom.start.y,
            segment_start_z=self.geom.start.z,
            segment_end_x=self.geom.end.x,
            segment_end_y=self.geom.end.y,
            segment_end_z=self.geom.end.z,
            segment_length=segment_length,
            slant_distance=situation.distance_to_Sp_dp,  # dp
            distance_d1=situation.distance_to_start_d1,
            distance_d2=situation.distance_to_end_d2,
            distance_q=q,
            lateral_displacement=lateral_displacement_sel,
            npd_interpolation_distance=target_distance_sel,
            npd_interpolation_thrust=npd_interpolation_power_setting,
            angle_beta=beta_sel,
            angle_gamma=situation.climb_angle_gamma,
            angle_phi=depression_angle_phi,
            bank_angle=situation.bank_angle_epsilon,
            engine_install_correction=lateral_directivity_correction_value,
            lateral_attenuation=lateral_attenuation_sel,
            baseline_SEL=baseline_SEL,
            speed_correction=speed_correction,
            Lmax_noise_fraction=noise_fraction_lmax,
            noise_fraction=deltaF_sel,
            start_of_roll_correction=deltaSOR,
            acoustic_impedance_adjustment=delta_impedance,
            segment_SEL=segment_SEL,
            segment_Lmax=segment_Lmax,
            substitution_adjustment=self.level_adjustment_db,
        )

    def get_end_point_levels(
        self,
        receivers: Points3D,
        ac: ANP_Aircraft,
        anp: ANP_Database,
        meteo: MeteoConditions,
    ) -> np.ndarray:
        """
        Instantaneous A-weighted level at the receivers with the aircraft at the end of the
        segment, heading along it: the NPD LAmax at the slant distance and end power, with
        the corrections of a single source position (Doc 29 5th ed. Vol 2 §4.5): engine
        installation, lateral attenuation, impedance and, behind a departure on the ground,
        start-of-roll directivity. No duration or finite-segment term, which belong to the
        exposure of a segment, and no sound travel time. Not a Doc 29 quantity.
        """
        x, y, z = receivers.x, receivers.y, receivers.z
        p, start, operation_type = self.geom.end, self.geom.start, self.operation_type
        ground_distance = np.hypot(x - p.x, y - p.y)
        d = np.hypot(ground_distance, z - p.z)
        height = np.maximum(p.z - z, 0.0)  # a receiver above the aircraft: zero elevation angle (Vol 2 §4.5 fn 19)
        sin_beta = np.divide(height, d, out=np.ones_like(d), where=d > 0.0)  # on the aircraft: 90°
        beta = np.degrees(np.arcsin(np.minimum(sin_beta, 1.0)))
        observer_side = self.geom.dx * (y - start.y) - self.geom.dy * (x - start.x)
        starboard = np.where(observer_side < 0.0, 1.0, -1.0)  # §4.5.2: φ = β ± ε, plus for observers to starboard
        phi = np.where(height > 0.0, beta + starboard * self.end_bank_angle, 0.0)

        power = np.full(d.shape, self.end_power_setting)
        level = (
            npd_levels(anp, ac.aircraft_id, "LAmax", operation_type, power, DistanceArray(d))
            + lateral_directivity_correction(ac, phi)
            - lateral_attenuation(beta, DistanceArray(ground_distance))
            + resolve_impedance_adjustment(meteo=meteo)
            + self.level_adjustment_db
        )
        if operation_type == "D" and self.is_ground_roll():
            horizontal = math.hypot(self.geom.dx, self.geom.dy)
            q = ((x - p.x) * self.geom.dx + (y - p.y) * self.geom.dy) / horizontal  # along the heading, from the aircraft
            level += start_of_roll_correction(ac, DistanceArray(q), DistanceArray(np.maximum(d, -q)))  # zero ahead of the aircraft
        return level

    def interpolate_speed(self, q: DistanceArray) -> SpeedArray:
        """
        Segment speed at the closest point of approach of each receiver (Doc 29 5th ed.
        Vol 2 §4.5.1): V² interpolated linearly along the segment (eq. 4-13a), the speed of
        the nearest end outside it; on the runway, the average of the end speeds (eq. 4-13b).
        """
        segment_length = self.geom.length()
        if self.start_speed <= 0.0 or self.end_speed <= 0.0 or segment_length <= 0.0:
            raise ValueError("Speeds and segment length must be positive for interpolation.")

        if self.is_ground_roll():
            # runway segments: Vseg is the average of the end speeds (Doc 29 5th ed., Vol 2 §4.5.1, eq. 4-13b)
            return SpeedArray(np.full(q.shape, (self.start_speed + self.end_speed) / 2))

        frac = np.clip(q / segment_length, 0.0, 1.0)  # q < 0: start speed, q > L: end speed
        V_sq = self.start_speed ** 2 + frac * (self.end_speed ** 2 - self.start_speed ** 2)
        return SpeedArray(np.sqrt(np.maximum(V_sq, 0.0)))
