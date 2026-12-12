# GrYViN

## Space Race ground segment

Company `co-36971`, home spaceport `earth_baja` (Punta Colonet, 30.97 N, 45 m,
azimuth corridor 80–200 deg).

## Launch azimuths from Baja
`cos(inc) = cos(lat) * sin(az)`, so from 30.97 N:

| Target shell | inc | azimuth |
| --- | --- | --- |
| `leo_return` | 51.64 | **133.63** (46.37 is outside the corridor) |
| `sso_polar` | 97.6 | **188.87** |
| `leo_freeflyer` | 28.5 | unreachable directly — needs a plane change |
| `leo_equatorial` | 2.5 | unreachable directly — needs a plane change |

## Layout
- `physics/` — constants, vehicle, atmosphere and the 0.5 s RK4 twin, all built
  from `/docs/physics`. Free to run, unlimited.
- `flight_sw/ascent_v1.py` — the onboard ascent `step(telem, mem)`. Python-subset source.
- `flight_sw/reentry_v1.py` — the onboard capsule-entry `step(telem, mem)`.
- `physics/reentry.py` — the reentry twin (heating, ablation, lift, chutes).
- `sim/run_ascent.py` — one flight. `sim/dispersion.py` — the seeded ascent sweep.
- `sim/reentry_dispersion.py` — the reentry gate; `--envelope` for the entry-angle table.
- `tools/lint_vm.py` — rejects what the VM will not compile, before it costs money.
- `docs/` — the five ICDs, scraped, plus the live catalog and OpenAPI.

## Status
Ascent: qualified on the organizers' test stand twice (empty at azimuth 90;
13 t at azimuth 133.63, the `leo_return` heading). The local twin is
calibrated on the first trace and predicted the second to the step: cutoff at
T+568.0 s with 15.21 t of propellant left. Locally, 110/110 seeded runs reach
orbit across wind 0–40 m/s with 13 t on board.

Upper-stage delta-v left after reaching LEO at azimuth 133.63 (calibrated
twin; due east adds about 0.12 km/s):

| Payload | Propellant left | delta-v left | Reaches |
| --- | --- | --- | --- |
| 0 t | 27.1 t | 4.85 km/s | GEO only just (needs ~4.2–4.8), carrying nothing |
| 4 t | 23.5 t | 3.77 km/s | LEO only |
| 7 t | 20.8 t | 3.11 km/s | LEO only |
| 13 t | 15.2 t | 2.02 km/s | LEO only |

An earlier version of this table (6.3 / 4.8 / 4.0 / 2.6 km/s) came from the
twin before calibration, when it was missing 4.2 t of upper-stage mass. The
starter upper stage cannot take a power satellite on to GEO.

Reentry (capsule, 4 m shield, L/D 0.3, chutes): 480/480 land at 6, 10 and 14 t,
commanded entry -3.5 deg +-0.5, density +-15 %, under all four unverified
assumption combinations. Peak 4.7 g, at most 0.12 t of ablator used. The
safe entry window is -2.5 to -7.5 deg; -2.0 or shallower skips out. 14 t
touches down at exactly the 8.0 m/s limit, so plan on 13 t or less. Over 14 t
fails (chutes alone stop at 14 t). Assumptions A1–A6 are listed at the top of
`physics/reentry.py`; one `atmospheric_reentry` HITL run settles them.

## Rules we are holding to
1. The controller is closed-loop. Every decision tests measured state; there is
   no timed schedule anywhere, because our RK4 and the server's will differ.
2. Nothing reaches a $2,000 HITL stand until the local sweep is 100%.
3. The team token lives in `.env` (gitignored). It is never committed, never
   pasted in a channel, never hardcoded.

## Run it
    python3 -I tools/lint_vm.py flight_sw/ascent_v1.py step
    python3 -I sim/run_ascent.py
    python3 -I sim/dispersion.py
    python3 -I tools/lint_vm.py flight_sw/reentry_v1.py step
    python3 -I sim/reentry_dispersion.py
    python3 -I sim/reentry_dispersion.py --envelope
