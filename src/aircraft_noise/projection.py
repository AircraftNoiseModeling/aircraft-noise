"""
Local planar frame for flight geometry, built on pyproj.

An azimuthal equidistant projection centred on the reference point maps WGS84
longitude/latitude to metres east (x) and north (y). Distances from the centre
are exact and directions are true, so within the few tens of kilometres a noise
study covers the frame behaves like a local east-north tangent plane.
"""

from pyproj import CRS, Transformer


class LocalProjection:
    """``(lon, lat) -> (x_m, y_m)`` in a frame centred on ``(lat0, lon0)``."""

    def __init__(self, lat0: float, lon0: float):
        self.lat0 = float(lat0)
        self.lon0 = float(lon0)
        self.crs = CRS.from_proj4(f"+proj=aeqd +lat_0={self.lat0} +lon_0={self.lon0} +datum=WGS84 +units=m +no_defs")
        self._forward = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True)
        self._inverse = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)

    def __call__(self, lon, lat):
        """Longitude/latitude (degrees, scalar or array) to east/north metres."""
        return self._forward.transform(lon, lat)

    def inverse(self, x, y):
        """East/north metres (scalar or array) back to longitude/latitude degrees."""
        return self._inverse.transform(x, y)

    def __repr__(self) -> str:
        return f"LocalProjection(lat0={self.lat0}, lon0={self.lon0})"
