# Event, clock and scoring

Reference. Facts only, each tagged with where it came from. Snapshot taken 2026-12-12 at 11:22 PST (tick 557).

## Sources

| Tag | Source |
|---|---|
| `site` | https://mntnview-hack.durableintel.com (home, `/sim`, `/quickstart`, `/docs`, `/docs/*`, `/resources`, `/cookbooks/*`) |
| `live` | https://space-race.durableintel.com public endpoints (`/v1/event`, `/v1/health`, `/v1/catalog`, `/v1/leaderboard`, `/v1/rfps`, `/v1/market/*`) |
| `brief` | Opening briefing, as recorded in our team plan. Not written on either site. |
| `discord` | Organizer posts in the event Discord |

## Event

| Item | Value | Source |
|---|---|---|
| Name | Systems of Intelligence: The Swarm Engineering Hackathon ("Space Race") | site |
| Hosts | Durable Intelligence and Anthropic; Microsoft provides venue and Azure | site |
| Date and place | Saturday 2026-12-12, Microsoft Silicon Valley, 1045 La Avenida St, Mountain View | site |
| Teams | Up to five people; 44 companies enrolled at snapshot | site, live |
| Our company | `GrYViN`, registered, NEV $4,158,444 at snapshot (about $800 spent, not yet in orbit) | live |
| Credits per team | $500 Anthropic, $500 Durable Intelligence API, $200 Azure | site |
| Cash prizes | None listed | site |

## Schedule (PST)

| Time | What |
|---|---|
| 10:30 | Build begins |
| 12:30 | Lunch |
| 15:00 | Submissions close; judges walk the floor and pick six finalists |
| 16:00 | Sponsor talks |
| 16:30 | Six finalists demo on stage, simulation livestreamed |
| 17:15 | Awards |

## Clock

The docs say one tick per real second. The live server says otherwise, and the live server is what counts.

| Item | Value | Source |
|---|---|---|
| Real time per tick | 2.5 s (`tick_ms: 2500`); measured 57 ticks in 144 s | live |
| Simulated time per tick | 8.64 h (0.36 days) | site, live |
| Match length | 10,080 ticks = 7.0 real hours, about 10 simulated years | live |
| Lunar cycle | 82 ticks | live |
| Tick at 11:22:40 | 557 | live |
| Match start (derived) | about 10:59:30 | derived |
| Tick at 15:00 (derived) | about 5,770 | derived |
| Tick at 16:30 (derived) | about 7,930 | derived |
| Tick 10,080 (derived) | about 17:59 | derived |

Rates worth memorising: 24 ticks per minute, 1,440 ticks per hour.

Whether scoring is read at tick 10,080, at 15:00 or during the 16:30 finals is not stated anywhere. See the open questions in `05-implications-and-open-questions.md`.

## Scoring

| Statement | Source |
|---|---|
| "Net Economic Value at Match End: Pure Off-World Physics & Open Sandbox" | live (`/v1/event`) |
| "The swarm that gets the furthest wins" (finals) | site |
| Judges select six finalists on the floor at 15:00, looking at "cloud logs, local test runs, onboard flight code, and Durable traces" | site |
| The rubric is blended: Claude Fable 5.2 as orchestrator, the Durable harness, Azure usage, NEV, and creativity | brief |
| Organizers do not want a room full of asteroid miners; they would like to see specialised swarms, such as flying other teams' payloads under negotiated contracts | brief |
| Expect a hands-off stretch where agents run alone | brief |
| The GitHub repo is submitted and read | brief |

The NEV formula and how each asset class is valued are in `02-economy-rules.md`.

## Rules that constrain how we may play

- Do not play through an interactive chat or tool-call loop. The hosted `/mcp` endpoint is for development and inspection, not live operations. (site, `/docs/skill`)
- The server keeps only 16 ticks of history (40 real seconds). Receipts, fills, scans and events vanish unless our own ingestor stores them. (site, live)
- The server never solves trajectories: every Earth launch needs `launch_azimuth_deg`, every transfer needs `tof_hours`. (site)
- Every vehicle and site boots with an empty onboard computer. (site)
- Team tokens get `403` on broadcast and admin routes. (site)
