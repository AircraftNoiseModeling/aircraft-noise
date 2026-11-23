import math
from dataclasses import dataclass

from aircraft_noise.flight_segment import FlightSegment
from aircraft_noise.geometry import Point2D, Point3D, Segment3D
from aircraft_noise.segmentation.ground_track import GroundTrack, TrackPoint
from aircraft_noise.segmentation.profile import ProfilePoint, SubdividedProfile
from aircraft_noise.units import Distance, Speed

MERGE_DISTANCE_THRESHOLD = Distance(10.0)  # minimum distance between points to avoid merging them

@dataclass
class FlightPoint:
    geom: Point3D
    speed: Speed
    power: float

def _interpolate_profile_at(points: list[ProfilePoint], d: float) -> ProfilePoint:

    if len(points) < 2:
        raise ValueError("At least two points are required for interpolation")

    points = sorted(points, key=lambda p: p.distance)

    if d < points[0].distance:
        p0, p1 = points[0], points[1]
        frac = (d - p0.distance) / (p1.distance - p0.distance)
        z = p0.altitude + frac * (p1.altitude - p0.altitude)
        return ProfilePoint(distance=Distance(d), altitude=Distance(z), speed=p0.speed, power=p0.power)

    if d > points[-1].distance:
        p0, p1 = points[-2], points[-1]
        frac = (d - p0.distance) / (p1.distance - p0.distance)
        z = p0.altitude + frac * (p1.altitude - p0.altitude)
        return ProfilePoint(distance=Distance(d), altitude=Distance(z), speed=p1.speed, power=p1.power)

    # find bracketing pair by index, compute frac, return new ProfilePoint
    for i in range(len(points) - 1):
        p1, p2 = points[i], points[i+1]
        if p1.distance <= d <= p2.distance:
            frac = (d - p1.distance) / (p2.distance - p1.distance)
            return ProfilePoint(
                distance=Distance(d),
                altitude=Distance(p1.altitude + frac * (p2.altitude - p1.altitude)),
                speed=Speed(math.sqrt(p1.speed**2 + frac * (p2.speed**2 - p1.speed**2))),
                power=math.sqrt(p1.power**2 + frac * (p2.power**2 - p1.power**2)),
            )

def _interpolate_track_at(points: list[TrackPoint], d: float) -> TrackPoint:

    if len(points) < 2:
        raise ValueError("At least two points are required for interpolation")

    points = sorted(points, key=lambda p: p.distance)

    if d < points[0].distance:
        p0, p1 = points[0], points[1]
        frac = (d - p0.distance) / (p1.distance - p0.distance)
        x = p0.geom.x + frac * (p1.geom.x - p0.geom.x)
        y = p0.geom.y + frac * (p1.geom.y - p0.geom.y)
        return TrackPoint(geom=Point2D(x, y), distance=Distance(d))

    if d > points[-1].distance:
        p0, p1 = points[-2], points[-1]
        frac = (d - p0.distance) / (p1.distance - p0.distance)
        x = p0.geom.x + frac * (p1.geom.x - p0.geom.x)
        y = p0.geom.y + frac * (p1.geom.y - p0.geom.y)
        return TrackPoint(geom=Point2D(x, y), distance=Distance(d))

    for i in range(len(points) - 1):
        tp1, tp2 = points[i], points[i+1]
        if tp1.distance <= d <= tp2.distance:
            frac = (d - tp1.distance) / (tp2.distance - tp1.distance)
            x = tp1.geom.x + frac * (tp2.geom.x - tp1.geom.x)
            y = tp1.geom.y + frac * (tp2.geom.y - tp1.geom.y)
            return TrackPoint(geom=Point2D(x, y), distance=Distance(d))


def _merge_close_points(points: list[FlightPoint]) -> list[FlightPoint]:
    result = [points[0]]
    for pt in points[1:]:
        prev = result[-1]
        if (prev.geom.distance_to(pt.geom) < MERGE_DISTANCE_THRESHOLD
                and prev.speed == pt.speed and prev.power == pt.power):
            result[-1] = pt  # keep the later point (matches legacy behaviour)
        else:
            result.append(pt)
    return result

def merge_profile_with_track(profile: SubdividedProfile, track: GroundTrack) -> list[FlightSegment]:
    profile_by_d = {p.distance: p for p in profile.points}
    track_by_d   = {tp.distance: tp for tp in track.points}

    all_d = sorted(profile_by_d.keys() | track_by_d.keys())

    flight_points: list[FlightPoint] = []
    for d in all_d:
        pp = profile_by_d[d] if d in profile_by_d else _interpolate_profile_at(profile.points, d)
        tp = track_by_d[d]   if d in track_by_d   else _interpolate_track_at(track.points, d)
        geom = Point3D(tp.geom.x, tp.geom.y, pp.altitude)
        flight_points.append(FlightPoint(geom=geom, speed=pp.speed, power=pp.power))

    flight_points = _merge_close_points(flight_points)

    segments: list[FlightSegment] = []
    for i in range(1, len(flight_points)):
        point = flight_points[i]
        previous_point = flight_points[i-1]
        segment = FlightSegment(
            geom=Segment3D(previous_point.geom, point.geom),
            start_speed=previous_point.speed,
            end_speed=point.speed,
            start_power_setting=previous_point.power,
            end_power_setting=point.power,
            # no bank angle: turns are not modelled (Doc 29 5th ed. Vol 2 §3.6.1, Appendix B4),
            # as in the Vol 3 reference cases (all B-2 bank angles are zero)
            start_bank_angle=0.0,
            end_bank_angle=0.0,
            operation_type=profile.op_type,
        )
        segments.append(segment)

    return segments
