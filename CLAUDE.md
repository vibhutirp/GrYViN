# GrYViN — handoff for the next Claude

Space Race hackathon (Durable Intelligence x Anthropic x Microsoft, 2026-12-12).
Company `co-36971` "GrYViN", home spaceport `earth_baja` (Punta Colonet,
30.97 N, elevation 45 m, launch azimuth corridor 80–200 deg).

## State as of this commit
- **Nothing has launched.** `asm_starter_lifter_1` is on the pad at
  `earth_baja` with 0 t of every propellant. No flight software uploaded.
  No HITL test-stand money spent. Cash ~$3.991M: the drop is DSN fees from
  telemetry pulls (see hard rule 7), not a launch or a test.
- Done: local physics twin + ascent controller. 330/330 seeded runs reach
  orbit locally: 110 each to `leo_return`, `leo_freeflyer` and `sso_polar` at
  their real azimuths (periapsis 200–217 km, apoapsis 230–232 km, e < 0.003,
  max Q 32 kPa, max 5.35 g, 27–32 t propellant left, SECO at ~500–525 s).
- The controller inserts into the same compact ~200 x 230 km parking orbit
  whatever the target shell is. The spec's insertion test only bounds
  apoapsis from above (< 4 x target_alt), so this passes for every Earth shell.
- Done: reentry twin + capsule entry controller. 480/480 local landings at
  6–14 t (see README "Status"). Not yet checked against the server.
- Not started: HTTP client/action wrappers, WebSocket ingestor + store,
  control daemon. Economy is deliberately deferred — team decision is to get
  to orbit first.

## Secrets
The team token (`sr-...`) is the company's only credential: whoever has it can
spend our cash and launch our rocket. It lives in `.env` (gitignored) as
`SPACERACE_API_URL` / `SPACERACE_API_TOKEN`. Get it from a teammate. Never
commit it, print it, paste it in a channel, or hardcode it. Before any commit,
check `git ls-files | grep -x .env` prints nothing.

## Run
    python3 -I tools/lint_vm.py flight_sw/ascent_v1.py step   # VM grammar
    python3 -I sim/run_ascent.py                               # one flight
    python3 -I sim/dispersion.py                               # 110-run sweep
    python3 -I -m unittest discover -s tests                   # 169 tests, ~17 s
    python3 -I tools/lint_vm.py flight_sw/reentry_v1.py step
    python3 -I sim/reentry_dispersion.py                       # 480-run reentry gate
    python3 -I sim/reentry_dispersion.py --envelope            # entry-angle table
Stdlib only. `run_ascent.py` and `dispersion.py` fly due east (azimuth 90) to
a 400 km target; the tests fly all three shells at their real azimuths.

## Files
- `physics/constants.py`, `vehicle.py`, `atmosphere.py`, `rk4.py` — the twin,
  from PHYSICS_SPEC verbatim. If a number disagrees with the spec, fix it here.
- `flight_sw/ascent_v1.py` — the real onboard ascent `step(telem, mem)`.
- `tests/` — spec constants parsed from the docs, twin physics, VM grammar and
  telemetry contract, every controller decision, and closed-loop flights.
  Run them before any upload or HITL run. They cover ascent only.
- `physics/reentry.py` + `flight_sw/reentry_v1.py` + `sim/reentry_dispersion.py`
  — reentry twin, capsule controller, and its gate. The twin's unverified
  assumptions A1–A6 are in the module docstring; each is a constructor
  argument so a HITL trace can correct it in one place.
- `docs/docs_*.txt` — the five ICDs as text. `docs/api/` — live catalog,
  OpenAPI, schema. Read these instead of guessing an endpoint or field.

## Hard rules (from the organizers' SKILL.md and from us)
1. Do not fly via a chat/tool-call loop. Hosted `/mcp` is for reading docs and
   spot checks; live operations belong to standalone code.
2. The controller stays closed-loop: every decision tests measured state,
   never elapsed time. Our RK4 and the server's will differ slightly; a timed
   schedule cannot absorb that.
3. The SECO gate is the spec's insertion criteria with margin — periapsis
   >= 145 km, e < 0.22, apoapsis < 4 x target_alt, then throttle 0.0. Do not
   tighten it to "near-circular": an earlier version did, threw away a valid
   orbit, and burned to escape. A second version missed the window on the
   620 km target the same way. The guidance may aim for a compact orbit, but
   the gate stays wide, and the last-chance cutoff (valid orbit, about to be
   lost) must stay in.
4. HITL stands cost $2,000 (flight) / $750 (autonomy) per completed run, any
   outcome, no refund. One person fires them, only after the local sweep is
   100% and the team agrees. Never auto-retry a test-stand POST on a
   transport error.
5. Every POST /v1/company/actions carries a deterministic `idempotency_key`.
   HTTP 200 means queued, not executed — the result is the `action_receipt`
   on the WebSocket stream.
6. VM grammar: `== None` not `is`; no lambda/class/try/with/del/assert/
   comprehensions; no `//=` `%=` `**=`; only `import math`; 24,576 B source,
   4,000 ops/step. Run the linter before any upload.
7. Telemetry pulls cost money. `GET /v1/company/telemetry` is free only twice
   per 16 ticks; every extra pull is billed $150–$5,000 (full state
   $2,500–$25,000). Do not poll it. Read the WebSocket stream into a local
   store and query that.

## Facts already worked out
- Azimuth from Baja (`cos inc = cos lat * sin az`): `leo_return` (51.64 deg)
  -> **133.63**; `sso_polar` (97.6) -> **188.87**. `leo_freeflyer` and
  `leo_equatorial` are not reachable directly (need a plane change).
  `leo_freeflyer` flown due east (azimuth 90) ends at 30.97 deg, 2.47 deg off:
  `dv_plane` ~327 m/s against ~6,400 m/s left in stage 2. Not yet verified
  that `launch_transit` accepts it or how it charges the plane change.
- Rotational assist is `465.1 * cos(lat) * sin(az)`: 399 m/s due east, 289 m/s
  at 133.63, -62 m/s (retrograde) at 188.87. `AscentSim` and `fly()` take the
  azimuth; it defaults to 90.
- Payload the twin carries to orbit with this controller: 25 t to
  `leo_return` / `leo_freeflyer`, 20 t to `sso_polar` (30 t and 25 t are the
  edge, with under 5 t of propellant left).
- Vehicle `bp_starter_lifter_mk1`: S1 methalox 410 t (319.8 LOX + 90.2 LCH4),
  9 x 890 kN, eps 16, reusable. S2 hydrolox 110 t (94.27 LOX + 15.73 LH2),
  2 x 580 kN, eps 78. Fairing 4.8 x 12.5 m, max_q 54,000 Pa.
- Exact refuel load: LOX 414.1 t, LCH4 90.2 t, LH2 15.8 t. RP-1 does not fuel
  this rocket.

## Known gaps in the twin — check against the first real trace
- `FAIRING_MASS_T = 2.0` in `physics/vehicle.py` is an assumption (the
  blueprint table gives none). Margin is large, but replace it with the real
  figure when a receipt or HITL trace shows it.
- Mass is advanced with step-start mdot, not inside the RK4 tableau.
- The telem keys come from FLIGHT_VM_SPEC but have not been seen live yet.
  The controller reads only: `r_m`, `body_mu_m3_s2`, `body_radius_m`,
  `v_radial_ms`, `v_tangential_ms`, `alt_m`, `dyn_pressure_pa`,
  `max_q_limit_pa`, `stage_fuel_t`, `stage_idx`, `v_rel_tangential_ms`,
  `v_air_ms`, `target_alt_m`, `fairing_attached`, `g_load`. If the first
  HITL run returns `script_error`, a missing key here is the first suspect.
  It also reads `max_thrust_kn` and `mass_t` with `telem.get(..., 0.0)`; if
  either is absent or zero it steers on `g_load` and still reaches orbit.
- Stage separation is commanded at <= 0.4 t of stage-one fuel, which is often
  0.0 t by the time it happens. Booster recovery needs > 0.1 t left, so it is
  not possible until that threshold and a booster program are added.

## Returning from orbit (why the reentry twin exists)
Zero-g goods (ZBLAN, biopharma, zero-g semiconductors) only settle on Earth
after physical reentry, and sell for $138k–$242k/t against ~$16–30k of inputs
per batch. A <= 13 t capsule could bring ~8 t home per trip. Open questions:
`shipyard_core` `fab_rate: 1.0` has no stated unit, and a capsule's
diameter / ablator / chutes can only be set through
`design_parametric_vehicle` (`HeatshieldSpec`); the plain `heatshield` module
lists only `aerobrake_shielding: 1.0`.

## Next steps, in order (each needs the team's go-ahead)
1. One flight HITL run: `POST /v1/company/test-stand/flight` with
   `blueprint_id: bp_starter_lifter_mk1`, `phase: ascent`,
   `launch_azimuth_deg: 133.63`, `script: <ascent_v1.py source>`. Compare its
   `flight_playback` trace against `sim/run_ascent.py` and calibrate the twin.
2. Buy propellant (`spot_trade`, node `earth`) and `refuel_assembly` with the
   load above.
3. `upload_flight_software` (phase ascent) -> `bind_flight_software` to
   `asm_starter_lifter_1` -> `launch_transit` to `leo_return`, azimuth 133.63,
   only when home weather is `clear`.
4. In parallel, by other people: WebSocket ingestor keyed by
   `(stream_epoch, seq)` (the server keeps only 16 ticks), then the 1 s
   control daemon.

## Scoring, from the opening briefing
Blended: Claude Fable 5.2 as orchestrator, the Durable harness (wired into the
team portal), Azure usage, net economic value, creativity. The repo is
submitted and read at the end — keep commits clean.
