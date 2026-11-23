# Overview

There are two ways of building flight path segments, and one noise calculation for both.

```mermaid
flowchart TD
    subgraph radar["From a radar track"]
        P["ADS-B points"] --> RP["RawPoint<br>in the airport frame"]
        RP --> MP["MovementProcessor<br>six stages"]
        MP --> N["ProcessedPoint<br>nodes with thrust"]
    end
    subgraph profile["From a Doc 29 profile"]
        FP["ANP fixed-point profile"] --> SP["Sub-segmented profile<br>§3.6"]
        GT["Ground track"] --> M["merge_profile_with_track"]
        SP --> M
    end
    N --> FS["FlightSegment"]
    M --> FS
    FS --> NR["Segment SEL and LAmax<br>at the receivers, chapter 4"]
    NR --> SC["Scene: event levels<br>and their aggregates, chapter 5"]
    ANP[("ANP database")] -.-> MP
    ANP -.-> FP
    ANP -.-> NR
    AP["Airport: frame,<br>runways, weather"] -.-> RP
    AP -.-> MP
```

- **From a radar track.** A [`Flight`][aircraft_noise.flight.flight.Flight] feeds the points
  of one movement to the [movement processor](movement_processor.md), which smooths them,
  tells the ground roll from the flight and estimates the thrust. Two consecutive nodes
  make a segment. See the [flights guide](guides/flights.md).
- **From a Doc 29 profile.** `aircraft_noise.segmentation` lays an ANP fixed-point profile
  along a ground track, with the sub-segmentations of Doc 29 5th ed. Vol 2 §3.6. The
  reference cases of Vol 3 are computed this way. See the [profiles guide](guides/profiles.md).
- **Noise.** Each [`FlightSegment`][aircraft_noise.flight_segment.FlightSegment] gives its SEL
  and LAmax at the receivers ([segment noise](segment_noise.md)). A
  [`Scene`][aircraft_noise.scene.Scene] sums them into event levels and equivalent levels.
  See the [scene guide](guides/scenes.md).

The ANP database gives the NPD data of the noise calculation, the fixed-point profiles and
the performance coefficients of the thrust estimation. The airport gives the local frame,
the runways and the weather of a radar study.
