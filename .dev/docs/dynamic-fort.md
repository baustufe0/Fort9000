# FORT 9000 – Dynamic fort (design)

Design of 27.12.2026 for an AI that decides **during the match** what its fort looks like, instead of building a plan
file. Status: phase 1 done (27.12.2026, `ai/rules.lua`, not loaded by the game yet), the rest is a proposal. Numbers marked *(start value)* are guesses to be tuned, everything else comes from the game's
`data/ai/ai.lua`, the API reference or our own docs.

## Decision in short

- The AI assembles the fort from **cells** (a rectangle of struts with a purpose), one at a time, and checks each cell
  against the building rules **in Lua, before** it is queued.
- It writes what it decides as ordinary actions at the **end of the `Fort` table**. The built-in AI goes on building,
  bracing, repairing and rebuilding them as it does for a plan.
- The first prototype keeps a **fixed opening** (the first part of Vanilla-8) and grows freely after it, on Vanilla only.
- The plans stay. A dynamic fort is one more entry in the draw, off by default until it passes the criteria below.

**This revises an earlier decision.** [ai.md](ai.md#reactive-build-modules) rejects searching free places at runtime because
there are "no rule checks in the game, and the fort-building rules are what most failures came from". That reason
stands, so the rule checks come first (phase 1), and nothing is placed that has not passed them.

## Goals and non-goals

| Goal | Measured by |
|---|---|
| Stands | no collapse without enemy fire in 10 minutes of building |
| Legal | refused devices (`CS_UNSTABLE`, `CS_OCCUPIED`, `CS_OBSTRUCTION`) no more often than Vanilla-8 |
| Shoots | every heavy weapon fires within 60 s of being finished (`FIREWAIT`, `FIRETRY`) |
| Reacts | the same opening against mortars, lasers and rockets leads to visibly different forts |
| Deterministic | two runs with the same inputs give the same action list |

Not goals of the prototype: beating Vanilla-8, hanging forts, 2v6, portals, missiles, moving forts, learning the
cell shapes from matches.

## How it fits the built-in AI

What the game's code does, and what the planner must therefore do:

| Fact (`data/ai/ai.lua`) | Consequence |
|---|---|
| `UpdateAI` builds `Fort[data.fortIndex]` and stops after one real action per run (`UpdatePeriod`) | the planner has time: one decision per finished cell, not per frame |
| Failed actions go to `data.Rebuild[index]`; lost parts are rebuilt from `Fort` | append at the end, never insert: no index has to be shifted (`CAI_InsertActions` has to shift five tables) |
| `data.fortIndex >= #Fort` counts as "no construction" and lengthens the pauses | keep a **look-ahead** of at least 8 queued actions *(start value)*; a cell is decided before the last one is finished |
| Actions name nodes by original id, mapped in `data.OriginalToActual` | new nodes get ids from an own range (from 50000) that no plan and no `AI_NODE_START` (10000) numbering uses |
| A new node goes to its source node's current position plus the planned offset | plan from **live** node positions, so a lean is not copied into every new storey |
| `BraceNewNode` looks for a `CREATE_LINK` of the new node anywhere in `Fort`, else it improvises up to two background braces | a cell is appended **as a whole** (nodes and all struts), before its first node is built; improvised braces are read back into the model |
| `FindDeformedNodes` deletes devices and nodes that moved too far from where they were created; a destroyed strut resets the tolerance to its minimum (30 on foundations) | sag is a danger of its own: the planner stops loading a column long before 30 |
| A rebuild repeats the old action, wherever the threat is now | the planner needs a **retire** step: clear `data.Rebuild` for cells it gives up |
| `CreateLink` does nothing during `EnumerateLinks` | first read the fort into a table, then decide |

Positions are real world coordinates: `Fort` is already offset and mirrored when the planner starts, so its actions skip
that transform. The planner keeps one sign, `dir` (+1: enemy to the right).

## Architecture

A new file `ai/dynamic.lua`, loaded with `dofile` at start like the other files, with everything in one table
(`CAI_Dyn`). Its state is in `data.CAI.dyn`. `ai.lua` calls it from `CAI_Think` (every 5 s) under `pcall`; on an error it logs
`ERROR dynamic` and the AI plays on with what is in `Fort`.

```
 world (once)      terrain, foundations, enemy side
        |
 sense (each step) live fort model: nodes, struts, stress, devices, damage; enemy posture; resources
        |
 goals             which need is the most urgent
        |
 propose           candidate cells for that need
        |
 check             rules, reservations, stability: reject or keep
        |
 score             best candidate that can be paid for
        |
 emit              append its actions to Fort, book its reservations
```

### 1. World model (once, after the opening)

- **Terrain:** the blocks' polygons (`GetBlockCount`, `GetBlockVertexCount`, `GetBlockVertexPos`), checked with `IsPointInGround`.
- **Foundations:** the API reference has **no function that tells an edge's surface**, and not every edge takes a
  foundation (Stalactites: only edges decorated "foundations"). Phase 2 uses a list per map. Later the AI can try a
  spot and remember a refusal (`CS_OBSTRUCTION`, nothing paid; phase 0).
- **Enemy:** direction and height of the enemy's reactors, which give the aim every gun lane needs (`CAI_AimElevation`).

### 2. Fort model (each think step)

`EnumerateLinks` gives every strut with material, health and **the engine's own stress**; `NodePosition` where its nodes
really are. From this:

- cells and storeys, matched to the planner's own cell list by node id;
- sag per cell (node now against node when built) and the highest stress per column;
- devices with their boxes (`rules.py`: `SIZE`, `BOX_TOP`, `BODY_SHIFT`);
- hits per area, from what Bastion's zones already count.

### 3. Cells

A cell is a rectangle on a column grid of about 100, resting on two nodes that exist. Kinds for the prototype:

| Kind | Shape | Carries |
|---|---|---|
| `base` | armour front post, one diagonal | nothing, supports a storey |
| `tech` | closed triangles in background bracing, built before the device | workshop, factory, munitions plant, upgrade centre |
| `eco` | wood, one diagonal | battery, store |
| `wind` | background bracing, 130 high, sandbag front | turbines |
| `gun` | X-braced, doors in front, high enough for the weapon's box | one direct-fire weapon |
| `nest` | background bracing, metal front door, no door roof | mortars, sandbags |
| `shield` | woodspam or armour in front of an existing cell | nothing |

Not only new cells: **upgrade** (wood to armour, add a door layer, add a brace) and **retire** are candidates too. A brace
is the cheapest answer to rising stress and has to compete with growth.

### 4. Reservations

A greedy builder blocks its own future. So space is booked before it is used:

- **Gun lanes:** two or three lanes at the front, one weapon per row, rows at least 50 apart. A lane is the area from the
  gun's back wall to the front edge of the fort plus the aim window to the enemy reactors. Nothing solid may be
  proposed in it except doors, and background bracing not in front of a buzzsaw.
- **Tech:** room for the munitions plant and the factory behind the reactor's front, booked at the start.
- **Wind:** 600 to both sides at the turbines' height free of solid parts taller than the turbines.

Reservations are given up only on purpose (a lane that lost its cell twice), and that is logged.

### 5. Goals

Every think step each need gets a value from 0 to 1. The highest one that can be served wins, with a bonus for the goal
already being worked on, so the AI does not switch back and forth.

| Need | Rises with |
|---|---|
| Stability | highest stress above 0.6, sag above 15 *(start values)* |
| Repair | destroyed struts and devices in cells worth keeping |
| Economy | income below what the wanted weapons cost, storage below the next price |
| Tech | the wanted weapon's prerequisite missing |
| Firepower | enemy weapons and tech, time without an own heavy weapon |
| Defence | posture (below), hits per area |
| Growth | nothing else urgent, resources near the cap |

The enemy's **posture** comes from the engine Bastion already has (`CAI_PostureScores`, `CAI_UpdatePosture`). It changes
which cells are proposed: against mortars nests with sandbags and machine guns, against AP snipers two or three doors in
a row, against lasers layers in front of the reactor, against buzzsaws an armour strut in every storey. `HeavyHold` stays:
saving for the first heavy weapon goes before growth.

### 6. Check

A candidate is tested as a whole, with everything already queued counted as built. The checks are the ones in
`rules.py`, ported function by function under the same names:

1. **Geometry:** strut lengths 37.5 (doors 49) to 205, new nodes at most 150 from their source, not in rock, no node
   within 20 of another it does not mean.
2. **Support:** both lower corners on a foundation, the starting fort or a finished cell; no overhang.
3. **Devices:** one per strut, `DEVICE_CLEARANCE`, `body_overlaps`, box clear of the floor above, `BODY_STRUT_PAD`.
4. **Fire:** `fire_blockers` and `aim_window` for the new weapon **and every weapon that stands or is booked**.
5. **Wind:** `wind_rays` for every turbine.
6. **Hidden tech:** `tech_hidden` before the device is queued.
7. **Reservations:** no overlap with a booked area of another kind.
8. **Stability:** see below.

The API has no call we know of that asks "would this be allowed?" without building. So the game's own answer comes only
when an action runs. A refusal is remembered as (kind, cell, device) and not proposed again unless the cell changes.

### 7. Stability

Three levels, added only as needed:

1. **Shape rules** (phase 2): no overhang, supports first, at most two storeys above the highest X-braced one, heavy
   weapons never in the top storey or right on another weapon's cell.
2. **Live stress** (phase 2): no new load on a column whose highest stress is above 0.7 or whose sag is above 20
   *(start values)*; brace it first. This is better than anything the generator has, because it is measured. Its limit:
   it shows a mistake only after the strut is built.
3. **Forecast** (phase 3, if 1 and 2 are not enough): `physics.py`'s solver in Lua, starting from the live fort, asked
   "what if this cell and its device stood?". In Python a whole 250-action replay takes about 3 s, so one solve is on the order
   of 10 ms; what the game's Lua needs has to be measured.

`CS_UNSTABLE` stays partly unexplained ([building-rules.md](building-rules.md#open-problems)). The planner therefore must cope
with refusals, not only avoid them: next candidate, never the same action for 90 s.

### 8. Score

`score = need × effect − cost − risk`, with

- effect: what the cell adds (income, a gun that can reach a reactor, protection of what was hit);
- cost: metal and energy against what is there and what comes in, plus the seconds until it works;
- risk: stress of the supporting column, exposure to the enemy's weapons, refusals nearby.

Ties are broken by position. A small choice between the best two through `GetRandomInteger` makes forts differ from
match to match and stays synchronised.

### 9. Emit

One cell becomes a list in this order: nodes from the nearest anchor, braces, front, then (once closed) the device. The
planner books its reservations, notes the first and last `Fort` index of the cell and logs it.

## Determinism and speed

- No `pairs` where the order decides anything: sorted lists or arrays, node ids as the last tie-breaker.
- No time measurement in decisions, no `GetRandomIntegerLocal`. The budget is a **count**, not a time: at most 12
  candidates checked per think step *(start value)*, the rest in the next one.
- Two AIs do not plan in the same frame (the built-in AI already offsets the teams).
- No bitwise operators (the tests run Lua 5.1).
- Replays: the built-in AI relies on `data` being right after a seek (`OnSeek`). The changed `Fort` table is **not** restored
  (phase 0): the planner keeps its actions in `data.CAI.dyn` and rebuilds `Fort` from there in `OnSeek`.

## What can be reused

| Part | Reuse |
|---|---|
| Fire control, targets, tempo, safety valves, door opening | as it is |
| Posture, `HeavyHold`, hit counting | as input to the goals |
| Sockets (`CAI_SocketRefill`, swaps, upgrades) | later: a `gun` cell registers itself as a socket at runtime |
| Modules, `FortStrip`, `FortDoorTrim`, zones | only for the opening; they name nodes of a plan |
| `rules.py`, `physics.py` | reference for the port and checkers of the result |
| `gen_fort.py` | not ported; its cell and door shapes are the model for the cell kinds |

## Testing without playing

The planner is plain Lua, so it can run outside the game:

1. **Rule port:** `rules_compare.py` (below, "Phase 1") runs both versions on every shipped plan and on broken ones; the results
   must be equal.
2. **Dry match:** a mock world (Vanilla's starting fort from its `.spr`, terrain from its `.fwe`, simple income) lets the
   planner build for 10 simulated minutes against scripted enemies: mortars, laser, rockets, snipers, nothing.
3. **Judged by the existing tools:** the resulting `Fort` is written as a plan file, and `rules.py` and `physics.py check` judge
   it like any other plan. The dynamic fort has to meet the same standard, by the same code.
4. **Determinism:** each dry match runs twice; the action lists must be identical.
5. **Damage:** struts and devices are removed at given times; the planner has to repair, brace or retire.

Only after that come matches. New log lines, all `[CAI] T<team>`: `DYN GOAL`, `DYN CELL <kind> <cell> score= at=<index>`,
`DYN REJECT <rule> <count>`, `DYN REFUSED`, `DYN RETIRE`. The plan name in the `PLAN` line is `dynamic-1`, so `train.py` keeps its
results apart.

## Phases

| Phase | Content | Done when | Stop if |
|---|---|---|---|
| 0 | Engine questions 1-4 in one sandbox match (as Bastion's step 0) | answers are in [forts-api.md](forts-api.md) | `Fort` cannot grow safely at runtime |
| 1 | `rules.py` ported to Lua | same findings as Python on all shipped plans | - |
| 2 | Planner after a fixed opening, Vanilla, goals economy, tech, firepower, stability; dry matches, then a sandbox match | 5 dry matches without a rule error, physics `STANDS` or `WEAK`; 10 minutes in the game without a collapse | it still collapses with stability levels 1 and 2 **and** the forecast |
| 3 | Defence, repair, retire, all postures | 10 AI matches against Vanilla-8: every heavy weapon fires, refusals no more frequent than Vanilla-8's | - |
| 4 | Own opening, then a map without a plan (foundations by trial) | stands and shoots on a map nobody prepared | - |

**Phase 2 is the real test.** If the fort grows for ten minutes without falling or blocking its guns, the rest is
mostly tuning. Winning is expected late: Vanilla-8 carries the lessons of many test matches in its shape. The first gain is elsewhere:
maps without a plan, forts that were badly damaged, and an enemy that cannot be learned by heart.

## Risks

| Risk | Answer |
|---|---|
| Small errors add up, the fort leans | plan from live positions, stop at a sag of 20, brace first |
| Blocks its own guns | reservations from the start, check 4 on every cell |
| Builds a lot, decides nothing | `HeavyHold`, the firepower need rises with time |
| Never-ending repair of a lost front | retire: a cell lost twice is given up, its reservation freed |
| Same code, different result on two computers | counted budget, no `pairs`, determinism test; then a multiplayer match before publishing |
| `rules.py` and the Lua port drift apart | the comparison test runs in `run_tests.sh` |
| Improvised braces cross a lane | the fort model sees them; a brace in a lane is background bracing, only a buzzsaw minds |

## Open questions

1. ~~Is `Fort` restored with `data` when a replay is rewound?~~ **No** (phase 0). The planner has to keep its actions in
   `data.CAI.dyn` and rebuild the end of `Fort` from there in `OnSeek`, after jumps back and forward.
2. How long does one check of a cell take in the game's Lua with 400 struts, and one solver step? In plain Lua 5.1 (27.12.2026,
   Vanilla-8, 230 struts, 10 devices): the whole fort 4.8 ms, one gun's line of fire 0.06 ms, its aim window 1.6 ms, one turbine's
   wind 1.2 ms. So a candidate should be checked alone, not the whole fort each time.
3. ~~Does a failed `CreateNode` on rock cost anything?~~ No; rock without foundations answers `CS_OBSTRUCTION`, not `CS_NOGROUND`
   (phase 0), the same code as for a blocked place.
4. ~~Do appended actions with own node ids survive the loss and rebuild of their source node?~~ Yes (phase 0).
5. Where does the opening end? Proposal: after the first turbines and the workshop of Vanilla-8, so that both share the
   same first minutes and can be compared.

## Phase 0: the engine probe (built 27.12.2026, played the same day, all questions answered)

`ai/dynprobe.lua`, loaded only with `EngineProbe = { Dynamic = true }` in `ai/fortplans.lua` (never commit it switched on;
`publish.py` refuses it). It works on Vanilla with any plan; Vanilla-5 is the simplest (no sockets).

| Log line `DYNP ...` | Answers |
|---|---|
| `GROUND` | question 3: what `CreateNode` answers on rock in front of the fort (no foundations) and behind it (foundations), and what it costs |
| `TIME` | question 2: the rule checks in the game's Lua. "next call" is the fallback if the clock stands still within a frame |
| `LIVE` | whether the real fort can be read into a state for `ai/rules.lua` |
| `CUT`, `APPEND` | whether a plan can be cut off and `Fort` grow during the match (the hand-over of phase 2) |
| `LOSS` | question 4: whether appended actions with own ids come back after their source node was lost |
| `STATE`, `SEEK` | question 1: after a jump in the **replay** `own` (actions in `Fort`) must equal `remembered` (count in `data`) |

The match: Vanilla, one AI, no attacks, until `DYNP DONE` (about 5 minutes; at most about 9). Then the replay: jump back to the
first minute, let it run a minute, jump forward again. Read `log.txt` before Forts is started again.

**First match (27.12.2026, Vanilla, T102 on Vanilla-5):** the probe cut the plan at 22 s and then found no roof strut (it wanted
a strut under 125 wide whose ends carry 3 struts; the starting fort's roof beam is 148 wide, its rear end carries 2), so the AI
had nothing left to build. `APPEND`, `LOSS` and `SEEK` are still open. Since then the plan is cut only once a strut is found,
and the test uses the starting fort from the `.spr`. Answered:

- **Question 3, rock without foundations** (block 7, the slope in front): `CS_OBSTRUCTION` (-6), nothing paid; the longest try
  `CS_NODESTOOFAR` (-7). Behind the fort (block 4) a strut from the node *above* the foundation gives a foundation (about 70
  metal, 500 energy); along the surface from the foundation itself it is `CS_OBSTRUCTION` as well.
- **Question 2, speed in the game's Lua** (229 struts, 21 devices): `check_state` 7.7 ms, `build_state` 0.43, `aim_window` 4.4,
  `fire_blockers` 0.05, reading the live fort (66 struts) 0.95. So about 1.6 times the times of `lua5.1.exe` for `check_state`;
  one full check per second is affordable, not one per candidate.

**Second match (27.12.2026, same setup, fixed probe): `DYNP DONE` after 59 s.** Answered:

- **The hand-over works:** the plan was cut at action 145 (of 344) and nine own actions (ids from 50000) went on the roof beam.
  All struts stood after 4 s, the sandbags after 9 s: they were refused once (`CS_OBSTRUCTION`), and the built-in retry placed
  them.
- **Question 4, loss and rebuild:** node 50000, the source of the storeys, was salvaged. The rest of both storeys went with it;
  the built-in rebuild queued the own actions and had everything back after 13 s, sandbags last.
- **Question 1, `Fort` after a jump in the replay: it is not restored.** The replay runs the AI's Lua again. After the jump from
  90 s back to 10 s, `data` was that of second 10 (`index=126`, `remembered=0`, probe step 5), but `Fort` was still the later one
  (`fort=154 own=8` instead of `fort=344 own=0`). The storeys were built correctly again all the same, only because the probe cut
  `Fort` off at the same action a second time and so removed the leftovers by itself. A jump forward to a time after the change
  matched, because that `Fort` had already been made in this session; a jump forward straight from the start must be expected
  to find the original `Fort` with a later `data` (not tried).
- **The reactive modules had the same weakness** (not seen in a match, shown by `t_fortseek.lua`): a module went in twice after
  a jump back over it. Fixed the same day with `CAI_FortChange` and `data.CAIFortLog` ([ai.md](ai.md), Replays); the planner uses
  the same function.

## Phase 1: the rules in Lua (done 27.12.2026)

`ai/rules.lua` (table `CAI_Rules`) has every check of `rules.py` under the same name: `build_state`, `fire_blockers`, `aim_window`,
`door_gap`, `wind_rays`, `tech_hidden`, `node_chains`, `check_plan`, and the terrain tests of `terrain.py`. It calls no game function.
`check_state` takes a state instead of a plan, so the live fort can be checked once the planner reads it into one.

`.dev/tools/fortgen/rules_compare.py` gives both versions the same cases: all 24 plans, each with each of its modules, damaged
copies, and small forts right on the limits. Findings (text and order) and the numbers behind them are equal: 339 cases, 711
findings, 0 differences, every rule fired at least once. Twelve errors put into the Lua file on purpose were all noticed.
It runs in `run_tests.sh` (about 5 s).

Not covered: terrain and starting fort are compared on Abyss and Vanilla only (the generator has no terrain for the other
folders under their names), and nothing has run in the game's own Lua yet.

## Next step

Phase 0, then phase 2. Phase 1 is useful even if the dynamic fort is dropped: with the rules in
Lua, modules and sockets could check their place against the **real** fort before they build.
