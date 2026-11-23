# Flights from radar tracks

A `Flight` turns the radar or ADS-B points of one aircraft movement into Doc 29 flight
path segments, with a thrust estimated from the observed motion. This page shows how to
build one and what comes out; [the movement processor page](../movement_processor.md)
explains the processing.

## The airport

Every flight is modelled around an `Airport`: its reference point is the origin of the
local frame (x east, y north, in metres), its runways tell the ground roll from the taxi,
and its weather gives the air data.

```python
from aircraft_noise import Airport, Distance, Pressure, Runway, Speed, Temperature

eham = Airport(
    "EHAM", 52.308601, 4.76389, elevation=Distance.from_feet(-11.0),
    runways=(  # one Runway per direction: threshold, then the far end
        Runway("36C", 52.3018, 4.73750, 52.3314, 4.74003),
        Runway("18C", 52.3314, 4.74003, 52.3018, 4.73750),
        Runway("06", 52.2879, 4.73402, 52.3046, 4.77752),
        Runway("24", 52.3046, 4.77752, 52.2879, 4.73402),
    ),
    temperature=Temperature(12.0),
    qnh=Pressure(101_800.0),
    wind_from_deg=240.0,
    wind_speed=Speed.from_knots(10.0),
)
```

With the optional `traffic` library, `Airport.from_traffic("EHAM", temperature=...)` takes
the reference point, the elevation and the runways from its airport database.

The weather is the same for the whole study. The QNH matters: the height of a point is
its pressure altitude minus the pressure altitude of the field, and 1 hPa moves it by
about 27 ft.

## The points

A `RawPoint` is in the airport frame. `from_geographic` builds one from what ADS-B gives,
in its units: epoch seconds, latitude, longitude, pressure altitude (ft), ground speed
(kt), track (degrees) and, when known, vertical rate (ft/min).

```python
from aircraft_noise import from_geographic

points = [
    from_geographic(eham, t_s, lat, lon, altitude_ft, groundspeed_kt=gs, track_deg=trk, vertical_rate_ftmin=vr)
    for t_s, lat, lon, altitude_ft, gs, trk, vr in rows
]
```

Ground speed and track are required. The other fields of `RawPoint` are optional
(`vertical_rate`, `groundspeed_rate_kt_s`, `turn_rate_deg_s`, `bank_deg`,
`operation_type`, `cnt_lb`): a given value is used, a missing one is computed. A NaN
optional value is missing.

## The flight

```python
from aircraft_noise import ANP_Database, Flight

anp = ANP_Database.from_anp23()
flight = Flight.from_points(points, anp, eham, aircraft_id="737800")
```

The aircraft is either an ANP identifier (`aircraft_id`) or an ICAO type designator
(`icao_type="B738"`), resolved by `AnpMapper`: a table of overrides, then the EASA
substitution table, whose dB corrections are added to the levels of the departure and
arrival segments. A type that resolves to no ANP aircraft raises `UnmodelledAircraft`.

Points can also be fed one at a time, as they arrive:

```python
flight = Flight.for_aircraft(anp, eham, icao_type="B738")
for point in points:
    flight.append(point)  # False when the point is dropped: invalid, or not after the last one
```

`Flight.from_traffic(traffic_flight, anp, eham, icao_type=...)` takes a
`traffic.core.Flight` directly.

## What comes out

```python
flight.nodes          # ProcessedPoint, one per node
flight.segments       # FlightSegment between consecutive nodes
flight.runway         # the runway the low nodes are aligned with, for reporting

node = flight.nodes[0]
node.height, node.tas, node.cas       # Distance, Speed, Speed
node.on_ground, node.operation_type   # bool, "A" or "D"
node.cnt_lb, node.flap_id             # thrust per engine (lb), flap assumed by the force balance

flight.height.to_feet()               # arrays over the nodes
flight.tas.to_knots()
flight.cnt_lb
```

The nodes trail the points by the smoothing half window, 5 s: the last 5 s of a track
never become nodes. A segment carries the operation type of its end node, and its levels
are computed by `FlightSegment.noise_results` (see the [scene guide](scenes.md)).

## Configuration

`ProcessorConfig` holds the settings of each stage. `None` switches an inference off: the
quantity must then come with the points.

```python
from aircraft_noise.flight import ProcessorConfig, ResampleConfig, SmoothingConfig, ThrustConfig
from aircraft_noise.units import Weight

config = ProcessorConfig(
    smoothing=SmoothingConfig(half_window_s=3.0),       # a shorter delay for a live feed
    resample=ResampleConfig(min_dt_s=4.0),              # fewer, longer segments
    thrust=ThrustConfig(weight=Weight(65_000.0)),       # instead of the ANP default weight
)
flight = Flight.from_points(points, anp, eham, config, aircraft_id="737800")
```

A track whose operation type is known can carry it on every point
(`from_geographic(..., operation_type="D")`). With `operation=None` it must.
