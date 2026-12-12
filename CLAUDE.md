# GrYViN — handoff for the next Claude

Space Race hackathon (Durable Intelligence x Anthropic x Microsoft, 2026-12-12).
Company `co-36971` "GrYViN", home spaceport `earth_baja` (Punta Colonet,
30.97 N, elevation 45 m, launch azimuth corridor 80–200 deg).

## State as of this commit
- **Nothing has launched, but two satellites are built.** Packed kits
  `gryvin-powersat-a` (`kit-40145`) and `gryvin-powersat-b` (`kit-40320`)
  are at `earth_baja`: blueprint `gryvin_powersat_s1` = `bp-40143`,
  frame_orbital + 1 solar_power_transmitter + 1 radiator, 7.8 t and $98,790
  each. An earlier two-transmitter blueprint (`bp-39610`) was refused as
  orbit-only; see "What builds on Earth" below.
- **The rocket is fuelled and programmed.** `asm_starter_lifter_1` holds
  519.99 t of 520.0 at `earth_baja`, with `ascent_v1_c6b14f74`
  (`gnc-40670`) bound for ascent. The site program is uploaded as
  `site_power_v1_fabc983c` (`edge-40673`). 1 t of structural_parts and a
  little spare LOX/LH2 are in inventory at `earth_baja`. Cash $3,651,863 at
  tick 3777. The stream is on epoch 9.
- **The rocket carries 13.5 t of cargo, so one kit per launch.** A launch
  with both kits was refused at $0 (tick 3818): "payload mass 16.6t (cargo
  1.0t + kits 15.6t) exceeds cargo capacity 13.5t". The twin's 22 t figure
  is what the rocket can lift, not what the server lets it carry.
- **Launch 1 flew (tick 3898, `flt-41036`): 197.0 x 230.0 km at T+556.5 s,
  Max-Q 28.3 kPa, 4.8 g, payload 8.8 t, 18.8 t of propellant left** (the twin
  had said cutoff T+553.0 s with 19.1 t). Satellite `gryvin-powersat-a` is
  deployed at `leo_return` as `asm-41142`, bound to `edge-40673`, switched
  on, and earning about $320/tick. `plans/power_sat_launch.json` is
  complete. Kit b (`kit-40320`) is still at `earth_baja` with no rocket.
- The spent upper stage was scrapped at tick ~4058 (it had reached 373 K,
  health 0.79): "+16.7t metals, +11.1t structural_parts" now sit in our
  inventory at `leo_return`. We own no rocket. Satellite a at tick 4068:
  health 0.92, $31,910 of power revenue since tick ~3950 (about $270/tick
  averaged over sunlight and eclipse). Cash $3,683,754.
- `deploy_kit`'s receipt does carry the new assembly id. The launch receipt
  names the flight, not the assembly, so the daemon's `receipt_match` on
  the assembly id missed it and halted; `--skip launch` carried on.
- **The ascent controller is qualified on the live stand**, sha256
  `c6b14f74...`: empty at azimuth 90 (194 x 230 km, T+517.5 s, 28.2 t left)
  and 13 t at azimuth 133.63 (189 x 230 km, T+568.0 s, 15.2 t left). Both
  traces are in `tests/fixtures/`.
- **The twin is calibrated.** Two masses in `physics/vehicle.py` were measured
  from the first trace (fairing 1.6154 t; 4.2120 t of fixed upper-stack mass
  the blueprint formula does not include). The twin then predicted the second
  run exactly (cutoff step and propellant left) before it was fired.
  `tests/test_calibration.py` holds it to both traces.
- The controller inserts into the same compact ~200 x 230 km parking orbit
  whatever the target shell is. The spec's insertion test only bounds
  apoapsis from above (< 4 x target_alt), so this passes for every Earth shell.
  The live server ends the ascent itself 2 s after the orbit is valid.
- **Team business plan (v2): beamed-power satellites in `leo_return`.** One
  transmitter per satellite, because that is what the server will build on
  Earth. Launch 1 is `plans/power_sat_launch.json`: both kits plus 1 t of
  spare structural_parts, 16.6 t on board (the stand flew 13 t; the twin
  flies 16.6 t 110/110 with at least 11.5 t of propellant left).
- The satellite's site program `flight_sw/site_power_v1.py` (sha256
  `fabc983c...`) survived the stand's `kessler_debris` scenario: 72 ticks,
  health 1.0, full duty, 14 conjunctions avoided, no VM fault. `cme_storm`
  and `orbital_conjunction` have not been run.
- Done: reentry twin + capsule entry controller. 480/480 local landings at
  6–14 t (see README "Status"). Not yet checked against the server.
- Done: ground segment (`ground/`, `nav/`, `plans/`). The ingestor has run
  against the live stream. Plan progress lives in `runs/ground.db`
  (gitignored), so on another machine mark finished steps with
  `--skip STEP`; a resend under the same key is deduplicated by the server.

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
    python3 -I -m unittest discover -s tests                   # 452 tests, ~24 s
    python3 -I ground/ingestor.py                              # stream -> runs/ground.db ($0)
    python3 -I ground/ingestor.py --status                     # what the database holds
    python3 -I ground/daemon.py --plan plans/first_orbit.json --explain
    python3 -I ground/daemon.py --plan plans/first_orbit.json  # dry run, sends nothing
    python3 -I ground/daemon.py --plan plans/power_sat_1.json --explain   # launch 1
    python3 -I tools/lint_vm.py flight_sw/site_power_v1.py step_site
    python3 -I tools/hitl_flight.py --azimuth 133.63 --payload-t 13     # dry print
    python3 -I tools/hitl_autonomy.py --scenario cme_storm               # dry print
    python3 -u tracker/watch.py --serve 8787                    # rival/market tracker, public feeds
    python3 -I nav/windows.py leo_freeflyer geo_ring --from-tick 2400 --ticks 600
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
- `ground/` — `ingestor.py` (WebSocket stream -> SQLite, keyed by
  `(stream_epoch, seq)`), `store.py`, `ws_client.py` (stdlib RFC 6455),
  `api_client.py` (retry rules from the protocol; test stands are never
  retried), `actions.py` (builders + local validation against
  `docs/api/schema.json`), `daemon.py` (walks a plan file; reads only our
  database; sends nothing without `--live --allow <step ids>`; a step is done
  only when its `action_receipt`s arrive ok; any failure halts for a person).
- `nav/` — Kepler propagation from catalog elements, Lambert, departure-window
  finder (`windows.py`), launch azimuth / plane change, delta-v budget.
- `plans/first_orbit.json` — buy propellant, refuel, upload, bind, launch to
  `leo_return` at 133.63 with nothing on board. Superseded (the team plan
  says no empty launches).
- `plans/power_sat_single.json` — DONE live: registered the one-transmitter
  blueprint and built kit a. `plans/power_sat_kit_b.json` — DONE live: kit
  b. `plans/probe_earth_inputs.json` — DONE live:
  the refused test buy. Both are kept as the record of what was sent.
- `plans/power_sat_launch.json` — fuel, upload and bind both programs
  (pinned by sha256 to what the stands qualified), launch with the kit and
  spares, then deploy, bind the site program and switch on. Each step still
  needs the team's go-ahead.
- `flight_sw/site_power_v1.py` — the satellite's onboard `step_site`.
  `tests/test_site_power.py` covers its decisions and contract; there is no
  local twin of site physics.
- `tools/hitl_autonomy.py` — the $750 autonomy stand, same safeguards as
  `tools/hitl_flight.py` (dry print, `--fire --confirm-sha`, one POST).
- `tests/fixtures/` — the two real ascent traces. `tests/test_calibration.py`
  — the twin against them.
- `tracker/` (teammate's) — polls the public feeds, serves a read-only API on
  port 8787 (`/brief`, `/node?id=leo_return`, `/quote?sector=beamed_energy&add=4.5`).
  Checked against the server at tick 2911: clock, prices and our row agree.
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
- Payload the calibrated twin carries to orbit with more than 5 t of
  propellant left: 22 t to `leo_return` / `leo_freeflyer`, 18 t to
  `sso_polar`. (25 / 25 / 20 t before calibration.) 13 t to `leo_return`:
  110/110 seeded runs, winds 0–40 m/s, at least 14.9 t left.
- Upper-stage delta-v left in LEO (azimuth 133.63): 4.85 km/s empty, 3.77 with
  4 t, 2.90 with 8 t, 2.02 with 13 t. GEO needs ~4.2–4.8, so the starter upper
  stage cannot carry a power satellite there (README has the table).
- Power satellite: heat 139 kW generated against 258 kW rejected with one
  radiator; 840 kW generated against 29.5 kW drawn; 3 of 8 frame slots used.
- Beamed-energy market at tick 3139: $360/MWh, supply 66 of capacity 129 (it
  was ~$474 and nearly empty when the business plan was written). The
  tracker's quote for 4.5 MWh/tick is ~$1,590/tick. `leo_return` risk ~40%.
- Vehicle `bp_starter_lifter_mk1`: S1 methalox 410 t (319.8 LOX + 90.2 LCH4),
  9 x 890 kN, eps 16, reusable. S2 hydrolox 110 t (94.27 LOX + 15.73 LH2),
  2 x 580 kN, eps 78. Fairing 4.8 x 12.5 m, max_q 54,000 Pa.
- Tanks hold exactly 520.0 t (LOX 414.07, LCH4 90.2, LH2 15.73) and the
  server refuses a load that goes over: 414.1 / 90.2 / 15.8 was refused,
  "onboard propellant 520.10t exceeds active tank capacity (520.0t)". The
  plans load 414.06 / 90.2 / 15.73. RP-1 does not fuel this rocket.
- A full propellant load cost $119,056 at Baja (LOX $190/t, LCH4 $340/t,
  LH2 $606/t), not the ~$90K estimated earlier.

## Known gaps in the twin
- The two measured masses come from one stand trace and are confirmed by a
  second. We do not know what the 4.2 t is, and nothing proves a real launch
  (as opposed to the stand) carries the same.
- Mass is advanced with step-start mdot, not inside the RK4 tableau.
- **The live server is schema 18.3.0; the ICD text in `docs/` is 18.4.0 and
  does not match it.** The first HITL ascent run (tick 2328, azimuth 90,
  $2,000 charged) died at T+0 with `KeyError: 'body_mu_m3_s2'`: the ICD
  lists that key, the live flight computer does not send it. The controller
  now takes mu from
  `telem.get("body_mu_m3_s2")`, else `local_g_ms2 * r_m^2`, else Earth's
  constant. `docs/api/live_flight_computer.json` is the live key list (65
  keys); `tests/test_live_contract.py` flies the controller on those keys
  only. Refresh that file from `GET /v1/schema` (free) before any paid run.
  `tools/hitl_flight.py --fire` now does the same check and refuses to send
  if a required key is missing live.
- The controller requires only five keys (`telem[...]`): `r_m`,
  `v_radial_ms`, `v_tangential_ms`, `stage_fuel_t`, `stage_idx`. Every other
  reading (`body_radius_m`, `alt_m`, `dyn_pressure_pa`, `max_q_limit_pa`,
  `v_rel_tangential_ms`, `v_air_ms`, `g_load`, `fairing_attached`,
  `target_alt_m`, `max_thrust_kn`, `mass_t`, `local_g_ms2`) is read with
  `telem.get` and derived or defaulted if absent; the twin reaches orbit on
  the five alone. Two full stand flights have now run on the live VM.
- `docs/live_skill_v18.3.md` is the spec the live server serves. Its flight
  physics constants match the twin. It differs from the 18.4 ICDs in three
  ways that matter: no `body_mu_m3_s2`; pre-solved `apoapsis_m` /
  `periapsis_m` are sent; and the server **auto-SECOs** after 4 consecutive
  steps (2 s) inside the insertion box even while thrusting. Both stand runs
  ended that way (189–194 x 230 km), before our own 200 km cutoff.
- Stage separation is commanded at <= 0.4 t of stage-one fuel, which is often
  0.0 t by the time it happens. Booster recovery needs > 0.1 t left, so it is
  not possible until that threshold and a booster program are added.

## What builds on Earth (from live receipts)
- frame_orbital + **2** solar_power_transmitter + radiator (840 kW): refused,
  "requires Vacuum Orbital Shipyard assembly (use_local_fabrication=true at
  an orbital node with a deployed shipyard_core and required off-Earth BOM:
  0.80t refined_rare, 0.90t zero_g_semiconductors)". $0.
- frame_orbital + **1** solar_power_transmitter + radiator (420 kW): built,
  "packed payload kit ... 7.8t at earth_baja for $98790" (list price x 0.89).
- So the limit is on the design's size, not on the transmitter module. The
  spec's `vacuum_only` rule (over 300 m^2 of solar area, 220 m^2 of radiator,
  80 t of cargo, a shipyard frame, or any nuclear/electric module) fits, but
  the server did not name which limit was hit. A rival's flown compute design
  carries 360 kW of solar arrays.
- Earth does not sell refined_rare or zero_g_semiconductors (test buy, tick
  3416, $0): "Earth spot market does not sell raw planetary ores or space
  exports ... mine/fabricate off-Earth or buy from players". Nobody sells
  them on the orderbook either, so fabricating in orbit is out of reach
  without mining.
- Each satellite earns about half the earlier estimate: one transmitter is
  about 1.35 MWh/tick at 60% sunlight, roughly $480/tick at $355/MWh. A
  second identical kit costs $98,790 and rides the same launch: two kits
  plus spares is 16.6 t, 110/110 in the twin with at least 11.5 t of
  propellant left (the stand has flown 13 t).

## Site autonomy and the launch plan — what is not verified
- The spec publishes the `step_site` I/O contract and the bus temperature
  limits, not the hazard rules. The thresholds in `site_power_v1.py` (evade
  above 1.2% risk, repair below 92% health, shed load from 345 K) are ours.
  The debris scenario showed evading costs no duty; nothing shows what a flare
  does or whether dropping the load is the right answer to one.
- The stand flies a generic assembly, not our satellite. Its trace showed
  cryogenic tanks venting (`cryo_ullage`), which the satellite does not have
  but **the spent upper stage does**: it stays at `leo_return` as a live
  assembly with ~15 t of LOX/LH2. The spec warns a mishandled one overheats
  into a wreck and raises debris. The plan file does nothing about it yet:
  either `scrap_assembly` it or bind a program that vents.
- Not checked against the server: that `deploy_kit`'s receipt carries the new
  assembly id (`--skip deploy=<id>` supplies it by hand if not); where spare
  parts must sit for a $0 repair; whether power sales settle without
  `power_beam_target_node`; whether commands to `leo_return` are queued for a
  ground-station pass.
- `leo_return` is lit about 60% of the time: over ticks 3185–3215 the public
  node feed's `solar_flux` ran in blocks of ~4 samples at 0.94–1.02 then ~4 at
  0, mean 0.61. So expect roughly 2.7 MWh/tick per two-transmitter satellite,
  not the 4.5 that assumes constant sun: about $960/tick at $355/MWh, and
  about 260 ticks to pay back the kit and the propellant.

## Returning from orbit (why the reentry twin exists)
Zero-g goods (ZBLAN, biopharma, zero-g semiconductors) only settle on Earth
after physical reentry, and sell for $138k–$242k/t against ~$16–30k of inputs
per batch. A <= 13 t capsule could bring ~8 t home per trip. Open questions:
`shipyard_core` `fab_rate: 1.0` has no stated unit, and a capsule's
diameter / ablator / chutes can only be set through
`design_parametric_vehicle` (`HeatshieldSpec`); the plain `heatshield` module
lists only `aerobrake_shielding: 1.0`.

## Next steps, in order (each needs the team's go-ahead)
1. Launch: `ground/daemon.py --plan plans/power_sat_launch.json --live
   --allow launch` with the ingestor running, then `deploy_a`, `deploy_b`,
   `bind_site`, `switch_on`, one at a time. Home weather flips between
   clear, caution and scrub within tens of ticks; the launch step waits for
   `clear`.
2. After both satellites are earning, deal with the spent upper stage.
3. Still open: the launch gate thresholds, the spent upper stage (scrap or
   vent), and the `cme_storm` / `orbital_conjunction` stand runs.
4. Confirm earnings for ~20 ticks before a second launch, which needs a
   second rocket (the booster is expended: see Known gaps).
Live differences from the protocol ICD, found by the ingestor: retention is
32 ticks, not 16; `GET /v1/company/stream` has no `stream_epoch`; hello's
`buffer_evicted_before_seq` is always set.

## Scoring, from the opening briefing
Blended: Claude Fable 5.2 as orchestrator, the Durable harness (wired into the
team portal), Azure usage, net economic value, creativity. The repo is
submitted and read at the end — keep commits clean.
