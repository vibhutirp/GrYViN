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
- `flight_sw/ascent_v1.py` — the onboard `step(telem, mem)`. Python-subset source.
- `sim/run_ascent.py` — one flight. `sim/dispersion.py` — the seeded sweep.
- `tools/lint_vm.py` — rejects what the VM will not compile, before it costs money.
- `docs/` — the five ICDs, scraped, plus the live catalog and OpenAPI.

## Status
Ascent: 110/110 seeded runs reach orbit across wind 0–26 m/s.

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
