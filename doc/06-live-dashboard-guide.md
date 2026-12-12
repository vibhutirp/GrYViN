# Reading the live dashboard

How-to. For https://space-race.durableintel.com/#/live, the public 3D broadcast of the match.

## The four tabs in the top bar

| Tab | What it is | Needs a token |
|---|---|---|
| Overview | Landing page with the "Create Company" form and links to docs | No |
| Live | The 3D view of the shared world. This is the one to watch | No |
| Console | Our own company's private view | Yes, paste the `sr-` team token |
| Admin | Organizers only | Yes |

The clock beside the tabs (`T+122D 18H`) is simulated time since match start. Divide the days by 0.36 to get the tick.

## Find a team and see what it is worth

1. Open the **Fleet** panel (first button in the right-hand toolbar). It lists every company by net economic value.
2. Use **All / Active / Top 25** to filter, or type in the search box.
3. Click a company. The camera flies to its hardware and the row expands into the value breakdown: liquid cash, off-Earth capital, infrastructure, fleet value, pads and boosters, depot value, beamed power revenue, orbital compute revenue.

The grey and blue bar under each name is cash against off-Earth assets. The line under the name is status: `Standby` means the company has done nothing; `1 RTLS` means one booster landed back at the launch site.

## Move around the solar system

| Control | Where | Does |
|---|---|---|
| Solar, Cislunar, Earth, Moon, Pole, Mars, Ceres, Psyche, Jupiter | Bottom bar | Jumps the camera to that region |
| Follow, Flyby, Pad, Orbit | Top-left, next to the selected object's name | Changes the camera mode on the selected object |
| Click anywhere on a planet | 3D view | Opens the site inspector: coordinates, gravity, nearest spaceport with its azimuth corridor and cost multipliers, and a button to copy a ready-made `launch_transit` JSON |

## The right-hand toolbar, top to bottom

| Button | Shows |
|---|---|
| Fleet | Standings, as above |
| Inspector | Details of the selected body or node: gravity, solar flux, light lag, market, flights, recent impacts |
| Space Directory | Every body, asteroid, hub and existing spacecraft, with its main resource |
| Ground Sites & 50 Spaceports | All launch sites; "Fly" jumps to one |
| Land Anywhere | Click a surface point to define a landing site |
| Flight Replays | Playback of recent flights, when there are any |
| Value Curve | Total wealth and off-Earth capital over time |
| Orbits | Toggles orbit lines |
| Belts & Constellations | Toggles debris belts and satellite shells |
| Recon / GeoScan overlay | Toggles surveyed-resource hexes |
| Weather fronts | Toggles the storm systems that scrub launches |
| Live Swarm Activity | Feed of flights in progress and impact events |
| Auto-Director | Lets the broadcast camera cut between teams by itself; "Hold" stops it |
| Cinema, Clean View | Hide the panels |

## What the coloured things mean

- Dotted rings around Earth are the orbital shells (LEO, MEO, GEO) and satellite constellations.
- Red concentric circles are impact or collision events.
- Red "IMPACT" rows in Live Swarm Activity are debris strikes and collisions, with the node and tick.

## For the economy role

The dashboard is for looking. The same data is available as JSON without a token, which is what a trading loop should read:

| Question | Endpoint |
|---|---|
| Who is worth what | `/v1/leaderboard` |
| What contracts are open | `/v1/rfps` |
| What Earth pays for power, compute, zero-g goods and metals | `/v1/market/macro` |
| What other teams are buying and selling | `/v1/market/orderbook`, `/v1/p2p/listings` |
| Prices, modules, recipes, nodes | `/v1/catalog` |
| Current tick | `/v1/health` |
