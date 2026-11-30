# aircraft-noise

[![Tests](https://github.com/AircraftNoiseModeling/aircraft-noise/actions/workflows/tests.yml/badge.svg)](https://github.com/AircraftNoiseModeling/aircraft-noise/actions/workflows/tests.yml)
[![Docs](https://github.com/AircraftNoiseModeling/aircraft-noise/actions/workflows/docs.yml/badge.svg)](https://aircraftnoisemodeling.github.io/aircraft-noise/)
[![PyPI](https://img.shields.io/pypi/v/aircraft-noise)](https://pypi.org/project/aircraft-noise/)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.11-blue)](https://pypi.org/project/aircraft-noise/)
[![License: GPL v3+](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](https://github.com/AircraftNoiseModeling/aircraft-noise/blob/main/LICENSE)

**Documentation: <https://aircraftnoisemodeling.github.io/aircraft-noise/>**

Aircraft noise around airports in Python, after **ECAC.CEAC Doc 29, 5th edition** (*Report
on Standard Method of Computing Noise Contours around Civil Airports*, endorsed by DGCA/166
on 19 May 2026), Volume 2, the technical guide.

- **Segment noise model** (Vol 2 chapter 4): SEL and LAmax of flight path segments at
  receivers, from the NPD data of the ANP database. The tests reproduce the reference cases
  of Vol 3 Part 1, three aircraft on four routes: the segment SEL of Table B-2 within
  0.06 dB and the grid SEL of Table B-3 within 0.03 dB.
- **Flight paths from radar or ADS-B tracks**: smoothing, air data, departure or arrival,
  and a thrust estimated from the observed motion (force balance of Vol 2 Appendix B).
- **Scenes**: an airport, flights and receivers (points or grids), with the single-event
  levels, their aggregates (Vol 2 chapter 5) and a computation that follows a live feed.

Section and equation numbers in this document and in the code are those of the 5th edition.

## Installation

```
pip install aircraft-noise
pip install "aircraft-noise[airports]"   # airports and flights from the traffic library
```

Python 3.11 or later.

## Data

The package ships no aircraft data. `ANP_Database.from_anp23()` downloads the Aircraft
Noise and Performance (ANP) database, version 2.3, and the aircraft substitution table from
the EASA website on first use, and keeps them in the user cache directory (`cache_dir`
chooses another one). Check the terms EASA attaches to these data before using them.

`ANP_Database.from_test_workbook(path)` loads the workbook of Doc 29 Vol 3 Part 1 instead,
with its three reference aircraft (JETF, JETW, PROP).

## A flight from a radar track

```python
from aircraft_noise import ANP_Database, Airport, Flight, Pressure, Speed, Temperature, from_geographic

anp = ANP_Database.from_anp23()
eham = Airport.from_traffic(     # reference point, elevation and runways from traffic.data.airports
    "EHAM", temperature=Temperature(12.0), qnh=Pressure(101_800.0),
    wind_from_deg=240.0, wind_speed=Speed.from_knots(10.0),
)
points = [                       # ADS-B points in time order, in ADS-B units
    from_geographic(eham, t_s, lat, lon, altitude_ft, groundspeed_kt=gs, track_deg=trk, vertical_rate_ftmin=vr)
    for t_s, lat, lon, altitude_ft, gs, trk, vr in rows
]
flight = Flight.from_points(points, anp, eham, icao_type="B738")   # or aircraft_id="737800"
flight.nodes                     # ProcessedPoint: position, airspeeds, bank, on_ground, operation_type, cnt_lb...
flight.segments                  # FlightSegment between consecutive nodes
flight.height, flight.tas        # arrays over the nodes: DistanceArray (m), SpeedArray (m/s)
```

Quantities with a unit are instances of the classes of `aircraft_noise.units` (`Distance`,
`Speed`, `Temperature`, `Pressure`, `Weight`): floats in SI units with conversions, e.g.
`Distance.from_feet(1000.0)` or `speed.to_knots()`. `from_geographic` is the exception: it
takes what ADS-B gives, in its units.

An `Airport` can also be built by hand, with its runways (`Runway`): the runways tell the
ground roll from the taxi. `Flight.from_traffic` takes a `traffic.core.Flight` directly.
An ICAO type is resolved to an ANP aircraft by `AnpMapper`: a table of overrides, then the
EASA substitution table, whose dB corrections are added to the levels.

The track goes through six stages, one point at a time (`MovementProcessor`):

| stage | what it does |
|---|---|
| Validation | drops the points whose reported ground speed the positions contradict |
| Smoother | values and rates from a local polynomial fit over ±5 s |
| Kinematics | TAS from the wind, CAS, pressure ratio, bank angle; ground roll on the runways, taxi dropped |
| Operation | departure or arrival, per point |
| Resample | nodes at least 1 s and 10 m apart |
| Thrust | force balance in the air, rated take-off thrust or landing-roll schedule on the ground |

Every stage has its settings in `ProcessorConfig`, and `None` switches an inference off:
the quantity must then come with the points. See
[the movement processor page](https://aircraftnoisemodeling.github.io/aircraft-noise/movement_processor/) for the design.

## A scene

```python
from aircraft_noise import Distance, Receiver, Scene, SceneParameters

parameters = SceneParameters(segment_reach=Distance(25_000.0), max_segment_height=Distance(4_000.0))
scene = Scene(eham, flights=[flight], parameters=parameters)   # flights built around eham
scene.add_receiver(Receiver(52.33, 4.70, name="Zwanenburg"))   # 4 m above the ground by default
scene.add_receiver_xy(-3000.0, 8000.0)                         # east / north metres from the reference point
grid = scene.add_receiver_grid(Distance(25_000.0), Distance(1_000.0))   # 51 x 51 receivers

levels = scene.compute()
levels.sel, levels.lamax                  # (n_flights, n_receivers) dB(A); -inf where nothing contributes
levels.sel_total, levels.lamax_total      # all flights together: energy sum / maximum
levels.leq(24 * 3600.0)                   # equivalent level over a period (eq. 5-1a), optional weight per flight
levels.to_dataframe()                     # one row per receiver
```

The ground is flat, at the airport level. The two cut-offs of `SceneParameters` skip the
segments that cannot contribute at the scale of a large grid; without them every segment
counts.

A scene can also follow a live feed, one ADS-B point at a time. A segment contributes once,
when it is built, and nothing is recomputed; the levels trail the feed by the smoothing half
window (5 s) and equal a batch computation of the same flights.

```python
scene = Scene(eham, parameters=parameters, anp=anp)    # the ANP database creates the flights
scene.add_receiver_grid(Distance(25_000.0), Distance(1_000.0))
for icao24, typecode, point in feed:                   # a RawPoint and the aircraft it belongs to
    scene.add_point(point, icao24, icao_type=typecode)
levels = scene.update()                                # the levels so far
now = scene.instantaneous_levels()                     # A-weighted level at the latest settled instant
```

`instantaneous_levels` is not a Doc 29 quantity: each aircraft is a single source at its
position, with the NPD LAmax and the corrections of a position (no duration or
finite-segment term, no sound travel time).

## A Doc 29 profile on a ground track

`aircraft_noise.segmentation` builds the segments of an ANP fixed-point profile along a
ground track, with the sub-segmentations of Vol 2 §3.6. It is what the Vol 3 reference
cases are computed with.

```python
import numpy as np

from aircraft_noise.geometry import Point2D, Points3D
from aircraft_noise.segmentation.ground_track import create_from_routes
from aircraft_noise.segmentation.merge import merge_profile_with_track
from aircraft_noise.segmentation.profile import create_profile_from_fixpoints

anp = ANP_Database.from_test_workbook("Doc29-5th_Edition-Volume_3_Part_1-Workbook.xlsx")
aircraft = anp.get_aircraft_by_id("JETF")
track = create_from_routes([Point2D(0.0, 0.0), Point2D(30_000.0, 0.0)])   # start of roll at the origin
profile = create_profile_from_fixpoints(aircraft, anp, operation_type="D", profile_id="FPP", stage_length="1")
segments = merge_profile_with_track(profile, track)

receivers = Points3D(np.array([5_000.0]), np.array([500.0]), np.array([1.2]))
results = [segment.noise_results(receivers, aircraft, anp, meteo=None) for segment in segments]
sel = 10 * np.log10(sum(10 ** (r.segment_SEL / 10) for r in results))
lamax = np.max([r.segment_Lmax for r in results], axis=0)
```

## Examples

`notebooks/belevingsvlucht_noise_map.ipynb` computes the noise map of a demonstration flight
(B737-800, Schiphol); `notebooks/belevingsvlucht_live_map.ipynb` feeds the same flight point
by point and animates the footprint building up. Both need the ANP 2.3 database and the
`traffic` library.

## Limitations

- A-weighted SEL and LAmax only. No terrain model: the ground elevation at a receiver goes
  into its height. No line-of-sight blockage (Vol 2 §4.5.8). No lateral dispersion of
  tracks (§3.4.2).
- The NPD data are used as tabulated, with the impedance adjustment (§4.2.1). Their
  conditions of application (§2.5) are not checked, and their conversion to other
  atmospheric conditions (Appendix D) is not implemented.
- `segmentation` interpolates the ground track between its points: turns have no arcs and
  no bank angle.
- On a radar track the thrust is an estimate: ANP default weights unless one is given, and a
  flap setting chosen from the height and the CAS. A node is a radar point, so what happens
  between two points is spread over the segment, and the sub-segmentations of §3.6 are not
  applied. Negative thrust (decelerating segments) is reset to 1 lb per engine (§3.6.1
  footnote 13). The last 5 s of a track never come out of the smoother.
- The dB corrections of the EASA substitution table are added to the segment levels; this
  is EASA data, not a rule of Doc 29.
- Helicopters, gliders, microlights and military types are not modelled, nor aircraft whose
  NPD power parameter is an engine speed.

## Development

```
uv sync
uv run pytest
uv run ruff check src tests
```

The tests that need the ANP 2.3 database are skipped when it is not in the cache.

## License

GNU General Public License, version 3 or (at your option) any later version: see [LICENSE](https://github.com/AircraftNoiseModeling/aircraft-noise/blob/main/LICENSE).
