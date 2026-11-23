from dataclasses import dataclass

from aircraft_noise.geometry import Point2D, Segment2D
from aircraft_noise.units import Distance


@dataclass
class TrackPoint:
    geom: Point2D
    # distance along the track, relative to the runway threshold at Point(0, 0) (also the SOR for departures)
    distance: Distance

@dataclass
class GroundTrack:
    points: list[TrackPoint]


def create_from_routes(waypoints: list[Point2D]) -> GroundTrack:
    """Create a GroundTrack from a list of waypoints."""
    waypoints = _insert_threshold_origin(waypoints)

    track_points: list[TrackPoint] = []
    cumulative_distance = 0.0
    cumulative_distance_at_threshold = 0.0

    for i, wp in enumerate(waypoints):
        if i > 0:
            prev_wp = waypoints[i-1]
            segment_length = prev_wp.distance_to(wp)
            cumulative_distance += segment_length

        if wp == Point2D(0.0, 0.0): # runway threshold is the reference point for route distances
            cumulative_distance_at_threshold = cumulative_distance

        track_points.append(TrackPoint(geom=wp, distance=Distance(cumulative_distance)))

    for point in track_points:
        point.distance = Distance(point.distance - cumulative_distance_at_threshold)

    return GroundTrack(points=track_points)


def _insert_threshold_origin(waypoints: list[Point2D]) -> list[Point2D]:
    """Ensure the runway threshold at (0, 0) is included in the waypoints."""

    threshold = Point2D(0.0, 0.0)

    # Check if the threshold is already in the waypoints
    if any(wp == threshold for wp in waypoints):
        return waypoints

    # Find the segment whose projection of the threshold is closest to the threshold, and insert it there
    # we could insert the projected point on the segment instead of the Point(0, 0)
    # but we assume it is the responsability of ground track creation to ensure that the track goes through the threshold
    best_i = min(
        range(1, len(waypoints)),
        key=lambda i: Segment2D(waypoints[i-1], waypoints[i]).project_point(threshold).distance_to(threshold)
    )
    return waypoints[:best_i] + [threshold] + waypoints[best_i:]