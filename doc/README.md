# Context research: Space Race economy

Background for GrYViN's trading and sustainability strategy, gathered on 2026-12-12 from the hackathon site (mntnview-hack.durableintel.com) and the live match server (space-race.durableintel.com).

## Documents

| File | Kind | Contents |
|---|---|---|
| [01-event-and-scoring.md](01-event-and-scoring.md) | Reference | Event facts, schedule, the real clock, how we are scored |
| [02-economy-rules.md](02-economy-rules.md) | Reference | NEV formula, every cost, every way to earn, limits |
| [03-catalog-reference.md](03-catalog-reference.md) | Reference | Prices, recipes, modules, nodes, spaceports, generated from the live catalog |
| [04-live-snapshot.md](04-live-snapshot.md) | Reference | Standings, contracts, markets and hazards at tick 557 |
| [05-implications-and-open-questions.md](05-implications-and-open-questions.md) | Explanation | What the facts imply for strategy, and what we still need to find out |
| [06-live-dashboard-guide.md](06-live-dashboard-guide.md) | How-to | Navigating the live 3D dashboard |
| [07-tracker-api.md](07-tracker-api.md) | Reference | The tracker's routes for agents: live standings, markets, contracts, hazards, change feed |
| [08-public-data-dictionary.md](08-public-data-dictionary.md) | Reference | Every field of every public server feed, generated from live data |

## Six findings to carry into the strategy

1. **Score is net economic value, and the clock is slower than documented.** The server runs 2.5 s per tick for 10,080 ticks, ending about 17:59. Which tick is scored is unconfirmed.
2. **Doing nothing was winning early.** An untouched company is worth $4.16M; all eight companies in orbit at tick 557 were worth less. By tick 894 two had passed it (Banjo Aeronautics and Bluehats at $4.24M, each holding $1.0M to $1.7M of off-Earth assets) while the other twelve in orbit were still below. A launch only pays if its payload earns or holds value. By tick 1463 the leader was at $19.7M and gaining about $35,400 every tick from compute sold to Earth.
3. **Earth is the only server-paid buyer,** through four demand curves shared by the whole room. Power and compute are small and simple; zero-g goods and rare metals are several hundred times larger, empty, and hard.
4. **Contracts were nearly uncontested.** Four of six RFPs closed with no bids; the fifth went to its only bidder at 97% of the ceiling.
5. **No team-to-team trade existed yet.** No orders, listings, tariffs or messages.
6. **Debris risk is high and moves fast.** `leo_return` and `sso_polar` showed 100% collision risk at tick 557. By tick 894 `leo_return` was 54% and `leo_freeflyer` had gone from 0.5% to 47%. From tick 1631 every low Earth orbit shell read 100%, and teams operating there lost most of their off-Earth assets within about 150 ticks (see the tick 1809 update in the snapshot). See vibhutirp/GrYViN#2.

## Raw data

Full API responses and text copies of the docs pages are in `spacerace-docs/snapshot-tick557/`, which is git-ignored and local to the machine that pulled it.
