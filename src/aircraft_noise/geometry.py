
import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class Point2D:
    x: float
    y: float

    def distance_to(self, other: "Point2D") -> float:
        return distance_2d(self, other)

    def to_3d(self, z: float = 0.0) -> "Point3D":
        return Point3D(self.x, self.y, z)


@dataclass(frozen=True, slots=True)
class Point3D:
    x: float
    y: float
    z: float

    def distance_to(self, other: "Point3D") -> float:
        return distance_3d(self, other)

    def to_2d(self) -> Point2D:
        return Point2D(self.x, self.y)


@dataclass(frozen=True, slots=True)
class Points3D:
    """Points as arrays of coordinates of the same shape (metres): the array counterpart of ``Point3D``."""

    x: np.ndarray
    y: np.ndarray
    z: np.ndarray

    def __len__(self) -> int:
        return len(self.x)

    def subset(self, indices: np.ndarray) -> "Points3D":
        return Points3D(self.x[indices], self.y[indices], self.z[indices])


class Segment3D:
    def __init__(self, start: Point3D, end: Point3D):
        if start == end:
            raise ValueError("Segment start and end points cannot be the same.")
        self.start: Point3D = start
        self.end: Point3D = end

    def __repr__(self):
        return f"Segment3D(start={self.start}, end={self.end})"

    @property
    def dz(self) -> float:
        return self.end.z - self.start.z

    @property
    def dx(self) -> float:
        return self.end.x - self.start.x

    @property
    def dy(self) -> float:
        return self.end.y - self.start.y

    def length(self) -> float:
        return distance_3d(self.start, self.end)

    def to_2d(self) -> "Segment2D":
        return Segment2D(Point2D(self.start.x, self.start.y), Point2D(self.end.x, self.end.y))

    def project_point(self, observer: Point3D) -> Point3D:
        """Project a point onto the infinite line defined by a 3D segment."""
        position = self.relative_position(observer)
        return Point3D(self.start.x + position * self.dx, self.start.y + position * self.dy, self.start.z + position * self.dz)

    def relative_position(self, observer: Point3D) -> float:
        """Return the relative position of the observer along the segment (0=start, 1=end)."""
        seg_len_sq = self.length() ** 2
        position = ((observer.x - self.start.x) * self.dx + (observer.y - self.start.y) * self.dy + (observer.z - self.start.z) * self.dz) / seg_len_sq
        return position

class Segment2D:
    def __init__(self, start: Point2D, end: Point2D):
        if start == end:
            raise ValueError("Segment start and end points cannot be the same.")
        self.start = start
        self.end = end

    def __repr__(self):
        return f"Segment2D(start={self.start}, end={self.end})"

    @property
    def dx(self) -> float:
        return self.end.x - self.start.x

    @property
    def dy(self) -> float:
        return self.end.y - self.start.y

    def length(self) -> float:
        return distance_2d(self.start, self.end)

    def project_point(self, observer: Point2D) -> Point2D:
        """Project a point onto the infinite line defined by a 2D segment."""
        position = self.relative_position(observer)
        return Point2D(self.start.x + position * self.dx, self.start.y + position * self.dy)

    def relative_position(self, observer: Point2D) -> float:
        """Return the relative position of the observer along the segment (0=start, 1=end)."""
        seg_len_sq = self.length() ** 2
        position = ((observer.x - self.start.x) * self.dx + (observer.y - self.start.y) * self.dy) / seg_len_sq
        return position

def distance_3d(p1: Point3D, p2: Point3D) -> float:
    """Compute the 3D distance between two points."""
    return math.sqrt((p2.x - p1.x) ** 2 + (p2.y - p1.y) ** 2 + (p2.z - p1.z) ** 2)

def distance_2d(p1: Point2D, p2: Point2D) -> float:
    """Compute the plan-view distance between two points."""
    return math.sqrt((p2.x - p1.x) ** 2 + (p2.y - p1.y) ** 2)
