# Movement processor: from radar points to Doc 29 segments

Design of `aircraft_noise.flight`. The code follows this document: a change to one should
change the other. Section and equation numbers are those of ECAC Doc 29, 5th edition,
Volume 2.

## Overview

A `MovementProcessor` turns the radar points of one aircraft movement into the nodes of a
flight path. It is six stages in a row; each takes one point and returns the points it
settles.

```
RawPoint ─► Validation ─► Smoother ─► Kinematics ─► Operation ─► Resample ─► Thrust ─► ProcessedPoint
```

| stage | computes | drops | keeps between points |
|---|---|---|---|
| Validation | | points with a stale ground speed | 10 s of positions |
| Smoother | values and rates | | the points within ±5 s |
| Kinematics | TAS, CAS, δ, bank, on-ground flag | taxi | in flight, landed |
| Operation | departure or arrival | standing points | recent acceleration and vertical rate |
| Resample | distance along the path | points within 1 s or 10 m of the last node | the last node |
| Thrust | corrected net thrust | | touchdown distance, last airborne thrust |

Only the smoother delays the points: the latency of the processor is the smoothing half
window, 5 s.

Two consecutive nodes make a `FlightSegment`, with the operation type of its end node. A
flight has no operation type of its own.

## Input

A `RawPoint` is in the airport frame: `t_s`, `x_m`, `y_m` (east and north from the
aerodrome reference point), `height` above the airport (a `Distance`), `groundspeed` (a
`Speed`) and `track_deg`. `from_geographic(airport, ...)` builds one from ADS-B data in
their units (ft, kt, ft/min): it projects the position and takes the height from the field
pressure altitude. A NaN optional value is missing.

Ground speed and track are required: ADS-B positions are too noisy to compute the velocity
from them. The other fields are optional.

| quantity | given | missing |
|---|---|---|
| vertical rate, acceleration, turn rate | smoothed | slope of the height, the ground speed, the track |
| bank | as given | eq. B-14 from the ground speed and the turn rate |
| operation type | as given | acceleration on the ground, vertical rate in the air |
| thrust, lb per engine | as given | force balance, or the ground rules |

A given rate is used when the smoothing window holds enough of its values for the
polynomial order. A given operation type or thrust is used at the points that carry it.

## Stages

**Validation.** The straight-line speed over the last 10 s of positions must reach half the
reported ground speed, otherwise the point is dropped: ADS-B surface reports can repeat the
last airborne velocity for minutes after touchdown. The check is skipped while less than
half the window has been received.

**Smoother.** A least-squares polynomial in time (order 2) is fitted to the points within
±5 s of each point, on their timestamps: the constant term is the smoothed value, the linear
term the rate. A window with no point before the point takes the previous one, and a window
with no point after it the next one, when at most 30 s away; tracks with a point every 5 to
20 s need it. A point comes out once the points up to 5 s after it have arrived. Nothing is
flushed: the last 5 s of a track never come out. With `smoothing=None`, values are taken as
given and missing ones come from backward differences.

![The smoothing window around a point, and the point that lets it out](diagrams/smoother_window.svg)

**Kinematics.** TAS and its rate from the ground velocity minus the airport wind, CAS
(eq. B-8), pressure ratio (eq. B-4), bank from the turn rate (eq. B-14; zero on the
ground). A point below 10 m and within 30 m of a runway centre line, between its ends, is on
the ground: it is put 1 m above the runway (§3.5) and takes the ground thrust rules. Below
10 m off the runways it is taxiing and is dropped (§3.6.3). The 10 m allow for a pressure
altitude in 25 ft steps. A ground point after a point in flight is a landing: the aircraft
then stays on the ground while it is on the runway below 30 m, because the pressure altitude
can step up during the roll. An airport with no runway is refused.

```mermaid
flowchart TD
    R{"Height ≤ 30 m and within 30 m<br>of a runway centre line?"}
    R -- no --> L1{"Height ≤ 10 m?"}
    L1 -- yes --> T["Taxi: dropped"]
    L1 -- no --> F["In flight"]
    R -- yes --> L2{"Height ≤ 10 m?"}
    L2 -- yes --> G["On the ground:<br>put at 1 m, zero bank,<br>ground thrust rules"]
    L2 -- no --> S{"Landed, and over<br>the runway since?"}
    S -- yes --> G
    S -- no --> F
```

"Landed" is a ground point that followed a point in flight. With `ground=None` every point
is in flight.

**Operation.** At or below 5 kt the aircraft is standing and the point is dropped: a
take-off roll starts when the aircraft moves off on the runway, a landing roll ends when it
stops or leaves the runway. Otherwise the point is a departure or an arrival: on the ground
from the mean acceleration over the last 10 s (dead band ±0.5 kt/s), in the air from the
mean vertical rate over the last 60 s (±100 ft/min). Inside the dead band the previous type
is kept; with no previous type the point is dropped.

**Resample.** A point is a node when at least 1 s after and 10 m away from the previous
node. This adapts §3.6.7, which removes a point within 10 m of the previous one only when
the speeds and thrusts are the same.

**Thrust.** In the air, the force balance of Appendix B (§B1) at the node:

    N·CNT / (W/δ) = R·cos γ / cos ε + sin γ + a/g

with sin γ = ROC/V_T, ε the bank and a the TAS rate, all of them the node's own values. R
comes from the flap schedule of the node's operation type (`inference.flaps`), W from its
weight (`inference.weight`). On the ground the balance misses brakes and friction: a
departure takes the rated MaxTakeoff thrust (§3.6.2; eq. B-9 to B-11 at its CAS, B-12 at its
TAS for a propeller aircraft), an arrival the landing-roll schedule by distance from
touchdown (eq. B-79, B-81), starting from the last airborne thrust.

```mermaid
flowchart TD
    G{"Thrust given<br>with the point?"}
    G -- yes --> U["Used as given"]
    G -- no --> O{"On the ground?"}
    O -- no --> B["Force balance, §B1<br>R from the flap schedule<br>W of the operation type"]
    O -- yes --> T{"Departure<br>or arrival?"}
    T -- departure --> J{"Jet<br>coefficients?"}
    J -- yes --> RJ["Rated MaxTakeoff thrust<br>at the CAS<br>eq. B-9 to B-11"]
    J -- no --> RP["Propeller thrust at the TAS<br>eq. B-12, not below the<br>initial climb speed, eq. B-15"]
    T -- arrival --> LR["Landing-roll schedule<br>from the last airborne thrust<br>eq. B-79 and B-81"]
```

A thrust below 1 lb per engine is reset to 1 lb when the segment is built (§3.6.1
footnote 13).

## Configuration

Each stage has its settings. `None` switches an inference off, and the quantity must then
come with the raw points; without validation every point is kept, and without ground roll
every point is flight.

```
ProcessorConfig
├── validation: ValidationConfig | None      window_s=10, min_speed_ratio=0.5
├── smoothing:  SmoothingConfig | None       half_window_s=5, polyorder=2, max_neighbour_gap_s=30
├── bank:       BankConfig | None            min_turn_rate_deg_s=0.1
├── ground:     GroundRollConfig | None      height=10 m, runway_distance=30 m, landed_height=30 m
├── operation:  OperationTypeConfig | None   taxi_speed=5 kt, roc_window_s=60, level_roc=100 ft/min, accel_window_s=10, level_accel_kt_s=0.5
├── resample:   ResampleConfig               min_dt_s=1, min_distance=10 m
└── thrust:     ThrustConfig | None          weight, stage_length="1", landing_weight_fraction=0.9

MovementProcessor(airport, anp, aircraft, config)
```

Lengths and speeds are `Distance` and `Speed` values, e.g.
`GroundRollConfig(height=Distance(10.0))`. With `thrust=None` the ANP database is not needed.

## Live and batch

`push(point)` returns the nodes the point settles; `process(points)` pushes a complete
track. A batch track is the live feed fed in one go, so the two give the same nodes.

```python
flight = Flight.from_points(points, anp, airport, config, aircraft_id="737800")
flight.nodes, flight.segments            # settled so far (the last 5 s of the track are not)

scene = Scene(airport, anp=anp)
scene.add_point(point, icao24, aircraft_id="737800")   # per ADS-B point
levels = scene.update()
```

`Scene.add_point` starts a new flight when a point arrives more than `max_gap_s` (600 s)
after the flight's last node. Taxiing produces no node, so a turnaround separates an arrival
from the next departure, and a touch-and-go stays one movement whose type turns from A to D.
A flight with no node yet is only replaced after `max_gap_s` without any point: an aircraft
taxiing to its take-off keeps its flight.

## Accepted simplifications

- The last 5 s of every track are lost.
- The departure path starts at the first point on the runway above 5 kt: a line-up or a
  backtrack is part of the path, at the ground thrust rule.
- An aircraft crossing a runway while taxiing gives a few ground nodes: the track is not
  compared with the runway direction.
- The runway level is the airport level: the runway slope is not used.
- A touch-and-go, or a go-around that comes below 10 m over the runway, stays on the ground
  until it is above 30 m.
- A go-around that climbs for more than about a third of the vertical rate window becomes a
  departure, with the departure weight and flap schedule from then on.
- A loss of ADS-B coverage longer than `max_gap_s` splits a movement in two.
- No runway is identified for the path: `Flight.runway` identifies one from the low nodes,
  for reporting only.
