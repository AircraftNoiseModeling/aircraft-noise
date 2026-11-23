# Doc 29 profiles on a ground track

`aircraft_noise.segmentation` builds the flight path of a Doc 29 calculation from an ANP
fixed-point profile and a ground track, with the sub-segmentations of Doc 29 5th ed. Vol 2
§3.6. The reference cases of Vol 3 Part 1 are computed this way.

## Ground track

A ground track is a polyline in a local frame, in metres. Its origin is the start of roll
of a departure or the landing threshold of an arrival (§3.3.2).

```python
from aircraft_noise.geometry import Point2D
from aircraft_noise.segmentation.ground_track import create_from_routes

track = create_from_routes([Point2D(0.0, 0.0), Point2D(10_000.0, 0.0), Point2D(20_000.0, 5_000.0)])
[point.distance for point in track.points]   # distance along the track from the origin, m
```

The track is interpolated linearly between its points: a turn has no arc and no bank angle.

## Profile

```python
from aircraft_noise import ANP_Database
from aircraft_noise.segmentation.profile import create_profile_from_fixpoints

anp = ANP_Database.from_test_workbook("Doc29-5th_Edition-Volume_3_Part_1-Workbook.xlsx")
aircraft = anp.get_aircraft_by_id("JETF")
profile = create_profile_from_fixpoints(aircraft, anp, operation_type="D", profile_id="FPP", stage_length="1")
```

The profile points are sub-segmented: ground roll in speed steps (§3.6.2), initial climb
and final approach at fixed heights (§3.6.4), airborne segments with a large speed change
(§3.6.5). An arrival is put relative to the landing threshold, and no point is lower than
1 m (§3.5).

## Segments and levels

```python
import numpy as np

from aircraft_noise.geometry import Points3D
from aircraft_noise.segmentation.merge import merge_profile_with_track

segments = merge_profile_with_track(profile, track)

receivers = Points3D(np.array([5_000.0, 15_000.0]), np.array([500.0, 3_000.0]), np.array([1.2, 1.2]))
results = [segment.noise_results(receivers, aircraft, anp, meteo=None) for segment in segments]
sel = 10 * np.log10(sum(10 ** (r.segment_SEL / 10) for r in results))
lamax = np.max([r.segment_Lmax for r in results], axis=0)
```

`meteo=None` is the standard atmosphere for the impedance adjustment (§4.2.1).

`noise_results` returns a `SegmentResults` with every term of the segment results of Vol 3
Part 1 Table B-2, one value per receiver: geometry, NPD look-up, corrections and the
segment SEL and LAmax. For one receiver, `get_noise_results` returns floats, and
`to_dict()` the table row in its units.

```python
from aircraft_noise.geometry import Point3D

row = segments[10].get_noise_results(Point3D(5_000.0, 500.0, 1.2), aircraft, anp, meteo=None).to_dict()
row["baseline_SEL(dB)"], row["lateral_attenuation(dB)"], row["segment_SEL(dB)"]
```
