# FORT 9000 – AI

## Adaptive target selection

The priority lists of the built-in AI (`HeavyArmsPriorities`, `SmallArmsPriorities`) are re-sorted every `ThinkInterval` seconds.
Score per device type = base value (`Strategy.TargetValue`) + threat bonus.
Threat rises when an enemy weapon fires (`ThreatPerShot`), hits us (`ThreatPerHit`) or hits the reactor (`ThreatPerReactorHit`), and decays continuously (`ThreatDecay`). The bonus saturates: `ThreatWeight · T / (T + ThreatHalf)`. When an enemy weapon is destroyed, its threat drops to 70 %.

## Aggression by game phase and economy

- Phases: Early (< `EarlySeconds`), Mid, Late (from `LateSeconds`), each with its own factor.
- Plenty of metal (`RichMetal`) → factor × `RichBoost`; low metal/energy (`PoorMetal`, `PoorEnergy`) → factor × `PoorFactor`.
- Applied to `OffensiveFireProbability` (machine guns are excluded via `AggressionExclude`).

## Anti-air by incoming fire pressure

Counts enemy shots from mortars and missiles (`IndirectThreatTypes`). The more there are, the more `AntiAirFireProbability` is raised (up to `AntiAirBoostMax`).

## Fire control

The built-in AI only fires during build pauses and at most one weapon per cycle. FORT 9000 sets `HardThreshold = 0` (always ready to attack), raises the fire probability while building (`RebuildFireFactor`), and fires on its own timer (`Fire.Interval`), cycling through up to `WeaponsPerTick` ready weapons. Weapon types in `Fire.NoOffence` (default: the plain machine gun; the upgraded minigun is a separate type and keeps firing at the fort) never fire at the enemy fort (offensive and rebuild fire probability 0; they do little damage there and stay anti-air); the fire timer skips them without using up a turn, so snipers and other weapons fire instead.
**Smoke before rockets** (`Fire.SmokeCover`): rockets and EMP rockets are projectiles the enemy anti-air shoots down. While the team has a smoke launcher (`smokebomb`, `smokebomb2`), a rocket only fires from `MinDelay` (2 s) to `Window` (10 s) after one of the team's own smoke shells was fired (`OnWeaponFired`, timed in game seconds by the fire timer). When a rocket is ready without smoke, the fire timer fires a ready smoke launcher first; under smoke the ready rockets fire before the other weapons. `TryFireGun` is wrapped, so the built-in AI's own rocket shots are held the same way (a group that is already firing is not interrupted). Held rockets do not use up turns. After `MaxHold` (30 s) without smoke (launcher destroyed, reloading, no target or no energy) the rockets fire anyway (`SMOKE_TIMEOUT` in the log). A smoke launcher fires only as this cover, never on its own (the fire timer skips it, and the wrapped `TryFireGun` holds the built-in AI's own smoke shots): only when at least one rocket is ready and the team can pay for the smoke shell and every ready rocket together (`GetWeaponFireCost`, `CanAfford`, as the built-in AI checks a weapon group); otherwise it waits (`SMOKE_WAIT energy rockets=<n>` once, `SMOKE_WAIT off` when it fires again).
**Volleys** (`Fire.Volley`, default `Types = { firebeam }`, `MaxHold` 20 s): weapons of these types fire together, as
one group, at the same spot. The built-in AI fires a group (`TryFireGun(leader, group)`) at the leader's target;
weapon_pack gives firebeams no grouping affinity to each other, so without this they fire one by one at different
spots. A ready weapon of a volley type waits until every fully built one (`IsDeviceFullyBuilt`) is ready and the team
can pay for all their shots (`GetWeaponFireCost`, `CanAfford`); then the fire timer (or the built-in AI's own call,
via the wrapped `TryFireGun`) fires them as one group. After `MaxHold` seconds of waiting (partner reloading, under
repair or no energy) a weapon fires alone; with only one built, nothing changes. The fire timer starts or holds at
most one volley per tick, and the round robin skips the volley types without using up a turn. A volley skips the
built-in AI's random fire chance, as its group members do. Log: `VOLLEY <n> leader=<id> ids=<id,...> fired=<k>` (k: members no longer ready after the call; 0 when the leader found no target or the built-in AI opens doors and retries the group), `VOLLEY_HOLD
ready=<n>/<m> energy=<0|1>` (once when the wait starts or its reason changes), `VOLLEY_TIMEOUT <type> <id>
after=<s>s`. Used by Abyss-3 (27.10.2026). In its first match every volley failed with `ERROR volley: attempt to
index a number value` (the cost sum started at the number 0; the game's fire costs are resource vectors, so it now
starts from the first cost) and the firebeams fired one by one; no volley seen in a match yet.
**Anti-air first** (`Fire.AntiAirFirst`): flak and its upgrade, the shotgun, fire at the enemy fort only while the enemy has none of the `Threats` they should shoot down (mortars, heavy mortars, missiles, rockets, EMP rockets; counted every think step). With one of them they fire anti-air only, like `NoOffence` (offensive and rebuild fire probability 0); when the threats are gone their probabilities come back. Log on each change: `FLAK_HOLD on threats=<type:n,...>`, `FLAK_HOLD off`. Without a smoke launcher nothing changes. The timings are first guesses (the smoke bomb is a packed DLC weapon, its shell's flight time and cloud duration are not readable).
**Fire diagnostics:** the fire timer logs why an offence weapon did not fire, at most one line per weapon every `CAI_FIREWAIT_EVERY` (30) seconds and at once when the reason changes: `FIREWAIT <type> <id> avail=<0|1> ready=<0|1> code=<FIREFAIL name|-> queue=<0|1> m= e=` when it is skipped (not available, not ready to fire with the engine's reason, or an action such as opening doors pending), `FIRETRY <type> <id> fired=<0|1> code= [ray=<hit>:<side>:<material>@<x>,<y>] m= e=` after `TryFireGun` (fired = no longer ready, i.e. reloading; `fired=0`: the built-in AI declined - no target, chance or cost; `ray` = what the targeting ray towards the enemy reactor hits first, cast with the flags of the built-in `TargetObstructed`, in which the team's own background bracing blocks the ray).

**Buzzsaw** (`CAI_Defaults.Buzzsaw`, all plans, 07.11.2026): three volleys, then it destroys itself, so every volley
must count. `CAI_InitBuzzsaw` gives it its own target search only (`WeaponFindTargetFunction`,
`WeaponFireBlockedByStructure`, an empty priority list, no structure attempts): `CAI_BuzzsawTarget` casts a ray (own
background bracing blocks, `RAY_ALLIED_BG_BLOCKS`) to the platform point, then the centre, of each enemy device in
`Targets` order (turbines and storage first) and fires when the first hit is enemy wood (`Wood`: bracing, background
bracing, rope; `GetRayHitMaterialSaveName`) within `Near` (60) of that point, else at the first such wood within `Far`
(250); nothing of that kind, no shot. Log `BUZZSAW sight <type> <id> near|far material=<m> at=<x>,<y>` once per target.
Its blades are counted (`OnWeaponFired`); when the built-in AI queues it for rebuilding (`QueueDeviceRebuild`, before the
socket and the rebuild cap), `CAI_BuzzsawLost` rebuilds it at most `Rearm` (1) times per plan action and, with
`RearmNoTech`, not once a munitions plant or factory stands; otherwise it is dropped and its action leaves its socket (a
refill would build another weapon at its LinkT). Never a socket loss, never for the rebuild cap. Log `BUZZSAW lost <id>
action=<k> blades=<n> volleys=<v> spent=<0|1> rearm=<r>/<max> tech=<0|1> -> rebuild|drop`. Module trigger `NoTech`: only
while no plant stands. Test: `t_buzzsaw.lua` (mocked ray). Not seen in a match yet.

**Retire idle weapons:** a plan may list weapon types to sell once they have nothing left to hit: `FortRetire = {
sniper = 90 }` after the `Fort` table (written by `gen_fort.py` from a variant's `retire`; `CAI_LoadPlanFile` reads
it, the plan swap logs e.g. `RETIRE-CONFIG sniper2:90,sniper:90`). The fire control counts, per weapon of such a type, the seconds in
which `TryFireGun` left it ready (the built-in AI declined: no target in reach) while the team had at least
`CAI_RETIRE_MIN_ENERGY` (1000) energy (it also declines when it cannot pay a shot); a shot resets the count, also one the built-in AI fires through its own `TryFireGun` call (`CAI_RetireShot` in the wrapper; before 28.10.2026 only the mod's round robin counted, and Abyss-3 test 2 sold a sniper that had fired 17 times). At the
limit the weapon is sold with `DestroyDeviceById` and its plan entry dropped (`RETIRE <type> <id> idle=<s> shots=<n>
result=<r>`). The built-in AI does not rebuild it: it only rebuilds a deleted device it marked itself
(`DeviceDeleteToRebuild`). Used by Abyss-2's early sniper (27.10.2026; the player's idea: snipe the enemy's first
weapons, sell the sniper once none is reachable). First seen in Abyss-2 test 7: `RETIRE sniper2 ... result=-8`, the AP
sniper gone from the next snapshot on, so -8 is the game's result for a sale it carries out (not `DD_SUCCESS`).

## Build tempo by difficulty

Update period (`UpdatePeriod`) and repair period (`RepairPeriod`) are interpolated linearly between Easy / Normal / Hard. Construction and pause durations are configurable.

## Build safety valves

- **Give up rebuilds:** if a queued rebuild action is stuck for longer than `RebuildGiveUpSeconds`, it is discarded. If the AI is merely waiting for metal, the clock does not run. "Insufficient resources" only counts as waiting while metal is still rising; if metal stays flat above `BuildSkipMinMetal` for `StarvedFlatTicks` think ticks (e.g. at the storage cap, when an action costs more than can be stored), the clocks run again.
- **Skip actions:** if normal construction is stuck on one action for longer than `BuildSkipSeconds` despite enough metal (`BuildSkipMinMetal`), the action is skipped.
- **Rebuild cap:** the built-in AI queues every lost device for rebuilding (`CheckDeviceForRebuild` schedules `QueueDeviceRebuild`, which the mod wraps). Losses are counted per plan action; a loss within `RebuildCap.Window` (180 s, game time) of the one before continues the streak, a longer survival starts a new one. Once a streak passes `RebuildCap.Max[type]` (machine gun, minigun and smoke launcher: 3 rebuilds), the device stays lost for the rest of the match and its metal goes into the plan (`REBUILD_CAP action <k> <type> losses=<n> window=<s>s`). Types without an entry (turbines, mines, weapons other than these) are always rebuilt. Reason: on Vanilla-5 (25.10.2026) one machine gun on the prow was lost and rebuilt ten times in four minutes under mortar fire, while the AI was below 150 metal most of the match. On Abyss (`Maps.Abyss.Strategy` in `ai/fortplans.lua`, 27.10.2026) snipers are capped at 2 rebuilds and mortars at 3 (Abyss-2 test 6: a sniper lost four times, the mortars five times, metal below 150 for 56 % of the match).

## Reactive build modules

A plan is a fixed fort, and a player who sees it picks its gap: Vanilla-5 lost to a sniped laser, to laser plus
firebeam, to rockets and to mortars (`.dev/docs/history/vanilla-3-5.md`). Modules let the AI answer the weapons the enemy
actually builds without giving up the fixed opening: the plan still sets the opening and the economy, and a module is
a small, pre-generated and rule-checked build snippet that is put in front of the rest of the plan when scouting sees
its trigger.

**How the built-in AI makes this possible** (`data/ai/ai.lua`):
- It builds `Fort[data.fortIndex]` and moves on; failed actions go to `data.Rebuild[index]`. It already inserts
  actions into the running plan itself: `DiscoverLinks/Nodes/Devices` do `table.insert(Fort, data.fortIndex, action)`
  and advance `data.fortIndex`. Inserting at `data.fortIndex` without advancing puts actions *ahead* of the rest of
  the plan, which is what a module needs.
- Actions refer to nodes by original id, mapped through `data.OriginalToActual`. `CREATE_NODE` snaps to an existing
  node within 20 units (`SnapToNode`) and maps its id instead of building a second node, so a module may build
  nodes the plan also builds later (and the other way round).
- `OffsetFort`/`MirrorFort` (called before `Load`) renumber the AI's new nodes (`MakeAINodesInSequence`, from
  `AI_NODE_START` = 10000) and move all positions. Module actions must go through this transform, so they have to be
  in `Fort` when it runs.
- Index-keyed state: `data.Rebuild[index]`, `data.Frustration[index]` (keys), `data.Devices[deviceId] = index`
  (values), and the mod's `st.rebuildSince[index]`, `st.buildIndex`.

**How it works:**
1. **Plan file.** After the `Fort` table a plan may define `FortModules = { { Name = "counterbattery", Trigger =
   { Types = { "mortar", "mortar2" }, Count = 2 }, Requires = <plan action>, Actions = { ... } }, ... }` (a list, so the
   order is deterministic; `Count` defaults to 1). The `Fort` table and its header are unchanged, so the
   line-sensitive part stays as it is. `CAI_LoadPlanFile` also reads `FortModules`.
2. **Load.** On the swap (`CAI_TrySwapPlan`) every plan action is tagged with its number (`CAI_K`), and the module
   actions are appended to `Fort`, tagged `CAI_Module = <list index>` and shifted like the plan's own actions. The
   game's transform then renumbers and moves them with the rest. Right after the base `Load`
   (`CAI_ExtractModules`) the tagged actions are cut out of `Fort` into `data.CAIModules`, so the built-in AI never
   reaches them on its own, and `CAI_PlanPos` is rebuilt on next use so SHAPE diagnostics know the module nodes. Log:
   `MODULES <name>:<actions>,...`. The `PLAN ... actions=` count leaves the modules out.
3. **Scouting.** Each think step counts the enemy's devices by type (`GetDeviceCountSide(enemyTeamId)`,
   `GetDeviceIdSide`, `GetDeviceType`; already used for targeting). This is game state, so it is deterministic and
   replay-safe.
4. **Trigger.** A module fires once per match when the enemy has at least `Count` devices of its `Types` together
   (counted every think step, `CAI_UpdateModules`, not during a probe), or when the game time (seconds since the AI
   started) reaches `Time`: a module that is part of the plan's goal comes even against a player who builds nothing,
   and the enemy's devices only pull it forward. `After = <name>`: only once that module has gone in (e.g. heavy
   mortars after the mortars). If the AI has not yet passed plan action `Requires` (progress = the `CAI_K` of the
   last plan action before `data.fortIndex`), it waits. Several modules ready in the same step go in the order listed
   in the plan. The log names the reason: `trigger=mortar:2` or `trigger=time:150`.
   `Surplus = { Metal = m, Energy = e, Seconds = s }` (`CAI_SurplusReason`): the plan and every module inserted so
   far are built (`data.fortIndex > #Fort`), no rebuild is queued, and metal and energy have stayed at or above m and
   e for s seconds (default 20; a dip restarts the clock). It spends what the AI piles up once it has nothing left to
   build: in the archived matches most forts that finished their plan then sat at 800+ metal for 100-645 s (Vanilla
   worst). Chained with `After`, each module of the chain waits until the one before is built. Log:
   `trigger=surplus:m=1200,e=9000`.
5. **Insertion.** The module's `n` actions are inserted at `data.fortIndex` (copies, so a rebuild works on them like
   any plan action). All index-keyed state at or after that index moves up by `n`: keys of `data.Rebuild`,
   `data.Frustration` and `st.rebuildSince`, values of `data.Devices`; `st.buildIndex` is reset so the skip valve
   starts a new clock. Log: `[CAI] T<team> MODULE <name> trigger=<type:n,...> at=<index> actions=<n>`, and once
   when it starts waiting `MODULE_WAIT <name> trigger=<type:n,...> requires=<k> now=<plan action>`.
   The built-in AI keeps no other state by action index (`data.Rebuild` and `data.Frustration` are the only tables
   indexed that way in `data/ai/ai.lua`).
6. **Rebuild cap:** see [Build safety valves](#build-safety-valves); index-keyed like the rest (`st.rebuilds` moves
   with an insert).

**Generator:** a variant lists `modules` ([generator.md](generator.md#reactive-build-modules)): each is generated
with the plan's step syntax on the plan as it stands after a given step, and `rules.py` checks it inside the plan,
right after its `Requires`.

**First modules** (from the lost matches; the counters themselves are first guesses):

| Trigger (enemy builds) | Module | Lost to it |
|---|---|---|
| mortars | counter-battery mortars (Vanilla-6: `artillery`; the laser Vanilla-5's tower-top `counterbattery` went with that plan) | Vanilla-5, 25.10.2026 |
| rockets, EMP rockets | a second anti-air position (machine gun or flak) | Vanilla-5 |
| snipers, lasers, firebeams | a door or armour in front of the exposed weapons, an own sniper | Vanilla-5 (twice) |

**Rejected:** switching to a whole different plan mid-match (every combination of tails would have to be generated
and kept consistent with what is already built); building counters by searching free places at runtime (no rule
checks in the game, and the fort-building rules are what most failures came from).
A design that brings the rule checks into the game first: [dynamic-fort.md](dynamic-fort.md) (27.12.2026; so far only the rule checks, `ai/rules.lua`).

**Open questions, to test in a match with the first module:** what `CREATE_LINK` returns for a link
that already exists (module and plan sharing a strut); what a module costs against a starved economy; whether a
restart (key frame restore) keeps `Fort` and `data.CAIModules` consistent.

Test: `.dev/tools/tests/t_modules.lua` (hand-written module on Vanilla-3, team 102, mirrored).

### Replays

A jump in a replay puts `data` back but not `Fort` ([forts-api.md](forts-api.md)): after a jump back over a module, the module
was still in `Fort` and went in a second time. Since 27.12.2026 every change of `Fort` during the match (module put in, weapon of
a socket, socket given up, action out of its socket) goes through `CAI_FortChange`, which also records it in `data.CAIFortLog`.
`OnSeek` builds `Fort` again from the plan as loaded (`CAI_FortKeep`, a copy made after `Load`) and those records. Log:
`FORT_RESTORE actions=<before>-><after> changes=<n> index=<n>`. **Never change `Fort` during the match in another way.** Test:
`t_fortseek.lua` (72 jumps; the code before it got 60 of them wrong). In the game on 28.12.2026: a Vanilla-3 replay after a jump
from 9:59 back to 0:35 was the same as the match (992 build events), but that match never changed `Fort` (`changes=0`); a jump back
over a module has not been tried in the game yet. The dynamic fort's probe is left out on purpose: it shows what the game does by
itself.

## Sockets and repeatable modules (Bastion)

Branch `bastion` ([bastion-plan.md](bastion-plan.md)). A plan with `FortSockets` names its weapon places; every
device action in one carries `Socket = "<name>"` (written by `gen_fort.py`, `tag_sockets`; the game keeps unknown
action fields through its transform).
- **Socket state** (`CAI_InitSockets`, log `SOCKETS B1:sniper/cannon20mm/...`): per socket its `Loadouts` (the
  weapons `rules.py` accepted in that place, in order) and their tech (`Needs`).
- **Swap** (`CAI_SocketLost`, in the `QueueDeviceRebuild` wrapper before the rebuild cap): the built-in AI queues a
  lost device's action for rebuilding. A socket that loses its weapon `Strategy.Socket.SwapAfter` times (default 2),
  each loss within `Window` seconds (180) of the one before, gets the next loadout after the current one (an upgrade
  counts as its base, e.g. sniper2 as sniper) whose tech stands among the own devices: the action's `DeviceSaveName`
  is changed and the rebuild builds the other weapon in the empty socket. No reclaim (it refunds half and empties the
  socket for ~5 s, [forts-api.md](forts-api.md)). The rebuild cap's count for that action starts over. Log
  `SOCKET B1 lost sniper losses=1`, `SOCKET B1 sniper->cannon20mm action=19 swaps=1`, or `... no other loadout ready`.
  Only fully built tech counts (`IsDeviceFullyBuilt`). A weapon in `Fire.NoOffence` (the machine gun, which never fires
  at the enemy fort) replaces one that does only while the AI holds AntiAir.
- Socket upgrade (`CAI_SocketUpgrade`, every think step): a socket with `Upgrade = { ... }` whose living, fully built
  weapon is in `Strategy.Socket.Upgrade.From` (sniper, AP sniper, machine gun) is sold once the AI has held `Metal`
  (450) and `Energy` (3000) for `Seconds` (15): its plan action is set to the first upgrade whose tech stands (the
  posture's Prefer first, weapons no other socket holds before those another one does: a mix), the device is marked
  `DeviceDeleteToRebuild` and reclaimed with `DestroyDeviceById`, so the built-in AI queues the action for rebuilding
  (`CAI_SocketLost` sees `selling` and lets it through). One socket at a time in `Rank` order, `Hold` (60) seconds
  apart; a sale not seen within `Timeout` (60) is given up. Logs `SOCKET B2 sell sniper->laser action=38 result=-8
  m=900 e=9000 posture=Pressure` and `SOCKET B2 sold, rebuild as laser action=38`. Test: `t_upgrade.lua`.
  A weapon dearer than the storage (`CAI_Affordable`: `GetDeviceCost` against the highest metal / energy seen this
  match less 20 / 100) is never chosen, by an upgrade or a swap after losses; an upgrade also needs `AtHand` (80 %)
  of its cost now. The game takes the whole cost when a device is placed; its "not enough resources" comes back as a
  code the log names `CS_OCCUPIED` (Vanilla-8 test 4: three lasers at 1000 metal with a storage of 900-990, never
  built; inferred from the logs, not confirmed by a probe).
- Refill (`CAI_SocketRefill`, every think step): a socket with `Upgrade`, no device and no queued rebuild for `RefillAfter`
  (45) seconds is queued again with a ready, payable weapon, the next one on each try, `RefillEvery` (130) seconds apart.
  Logs `SOCKET B2 refill cannon20mm action=38 tries=1`. The firebeam is in `Upgrade.From`: it may be sold for a better one.
- Sniper sight (`CAI_InitSniperSight`, `CAI_SniperTarget`, plans with FortSockets, `Strategy.SniperSight`): the built-in
  search accepts any enemy strut in the line, so a sniper fires at a closed door. With `WeaponFireBlockedByStructure` and
  `WeaponFindTargetFunction` it fires only when a ray from the weapon reaches an enemy device, tested at its centre and
  15 and 30 above it. The AP sniper's ray may pass `Hitpoints` 600 (its PenetrationDamage: one door of 400, not two; the
  built-in 810 passes two), assuming the ray adds up the hitpoints it passes. Fire chance 1. Nothing visible: no shot,
  own door stays shut. Test: `t_sniper.lua` (mocked ray).
- Near (`SniperSight.Near`, 60): the ray must end that close to the point aimed at; another device on the way is no target.
- Front strip (`CAI_FrontStrip`, plans with `FortStrip = { {x, y, x, y}, ... }` in plan positions, `Strategy.FrontStrip`):
  below `Below` (150) metal in the first `Until` (300) seconds armour struts of the list become wood with `CreateLink`, as
  many per think step as the metal needs; at `RestoreAbove` (800) armour again, one per step, only struts still wood, once per
  strut (a round trip loses metal). Nodes are found by position: the game renumbers only the ids in the plan's actions, and
  `data.OriginalToActual` holds a node only after an action used it. Logs `STRIP -2844.7,309.73--2892.17,411.07 armour->bracing
  result=-15 m=50->130 t=15`, and `STRIP_SKIP` once per reason. Refund not confirmed yet: read it from that line. Test: `t_strip.lua`.
- `SocketVolley` (plans with FortSockets, replaces `Fire.Volley`): firebeam, laser, 20mm and cannon wait for each other, `MaxHold`
  90 s, and fire at the leader's target. While the whole group is ready and only energy is missing, other offensive weapons but
  the sniper hold (`volleySaving`). At the timeout as many fire together as can be paid (`VOLLEY_PART ids=`).
  `Classes` and `Gap`: beams (firebeam, laser) fire together, guns (20mm, cannon) fire together, and one class waits `Gap` (6) seconds
  after the other fired (`OnWeaponFired`): a beam burns the shells in its way.
- `Replace = true` on a module (`CAI_ModuleReplace`): its device takes over the socket; the old actions leave the socket and are
  not rebuilt, the old weapon is sold (`SOCKET M2 replaced mortar2->cannon20mm result=-8`).
- The socket's `Upgrade` order is its order of worth, also on a swap after losses. A first choice whose tech stands and that the
  storage can hold but that is not yet paid for is saved for, up to `Upgrade.WantWait` (120) seconds (`SOCKET B2 saving for cannon`),
  instead of buying the next one. `CAI_Affordable` takes the storage from the stores and batteries standing, or the most seen.
- First tech branch: `CAI_InitSockets` draws guns or beams (`TECH first=guns`). A module with `Trigger.Branch` of the drawn branch fires
  as usual; the other branch's only from its `Surplus`, once the drawn one's is in. `CAI_ModuleReplace` takes the weapon the tech allows.
- Empty sockets: a socket with no device in the plan is filled by a `Replace` module (`CAI_ModulePick`). `Trigger.Built`: a module waits for that own device. `Trigger.Drawn`: only if the match drew that tech branch. `Trigger.Tech`: a plant stands. `Trigger.EnergyAbove`: not below this much energy. `CAI_Defaults.RebuildHold`: while a lost heavy weapon is queued, the cheap weapons and upgrades wait. Module `Retire`: those sockets' weapons are sold and given up. `SocketVolley.FirstShot`: a heavy weapon's first shot does not wait for the volley. `Trigger.HeavyBuilt`: that many heavy weapons fully built. `Trigger.Reserve`: with `Afford`, its whole price plus this much metal. `Trigger.HeavyDone`: two heavy weapons built, or the first for `HeavyWait` seconds; also the gate for the other tech
  branch's surplus. A full storage for `CapSeconds` opens `HeavyDone` too. A heavy weapon refused (`CS_UNSTABLE`): its rebuild is parked after `RefusedWait` seconds for `ParkFor` seconds.
- A heavy weapon lost twice is not swapped back to the socket's small default: it is rebuilt.
- Module trigger keys: `Storage = true` (`CAI_StorageShort`: the standing heavy weapons' `EnergyShot` sum + `Margin` exceeds 3000 +
  2000 per battery), `Afford = true` (`CAI_ModuleAffordable`: waits for 80 % of its devices' cost, logs `MODULE_AFFORD`).
- `CAI_Defaults.HeavyHold` (modules with `Afford`): while no heavy weapon stands and a heavy weapon's module waits only for its price, the plan's own new nodes and devices wait (`CAI_HeavyHolds` in the `ExecuteFortAction` wrapper: skipped like an action short of resources, no frustration), so the metal adds up. Links (a new node gets its bracing), `Keep` (mines, turbines, stores, batteries), module actions (`CAIModule` on the copies) and rebuilds go on. `MaxSeconds` (120), then `FreeSeconds` (30) free. Logs `HEAVY_HOLD on|free|off t= m= e= for=<module>`. Stalactites-5 2v2 of 15.11.2026: plant at ~370 s, the plan spent the metal until 470 s, the first laser placed at 529 s. Test: `t_heavyhold.lua`.
- Module trigger key `Heavy = n` (`CAI_HeavyCount`): that many own heavy weapons stand (Vanilla-8's turbine4 and turbine5).
- `CAI_SocketSet(name, weapon)`: every action of the socket names the weapon, and `current` makes modules going in later follow
  it; an upgrade action left over would build its precursor on the empty strut.
- Log every 60 s (`CAI_LogCombat`): `COMBAT t= reactor= enemy= sniper=seen:,pierced:,hold: shots=` and `DEALT t= dev=`,
  `link=`, `band=` (own hits by weapon on devices and struts; band: top above y 75, mid, low below y 300).
  A later upgrade module for the old weapon then finds another device there and is given up by the built-in AI.
- **Repeat / Cooldown** on a module (`FortModules`, `Repeat = n, Cooldown = s`): after it went in, it may go in n more
  times, each at least s seconds after the last, while its trigger holds (log `MODULE <name> ... repeat=<k>`). Every
  insert puts in copies of the module's actions (`CAI_CopyAction`). Meant for zone reinforcements (step 3).

Test: `.dev/tools/tests/t_sockets.lua`.

### Zone hit map

A plan with `FortZones` (boxes in plan coordinates, team 1) gets a hit map:
- **Nodes to zones** (`CAI_MapZones`, at the plan swap before any transform): every node the plan or its modules name
  gets the zone its planned position lies in (log `ZONES-MAP zones=5 nodes=99`). A hit node's zone is found through
  the reverse of `data.OriginalToActual` (`CAI_ZoneOfNode`, rebuilt at most once per think step).
- **Damage** (`CAI_ZoneDamage`): `OnLinkHit` on an own strut by an enemy projectile adds its damage (own projectiles
  are ignored: the AI's EMP rocket hit its own door, [forts-api.md](forts-api.md)); `OnLinkDestroyed` of an own strut
  adds `Strategy.Zone.BreakDamage` (100) unless the AI deleted it (`LINKBREAK_DELETE`): this is how beams and splash,
  which `OnLinkHit` does not report, are counted. Device hits are not counted (devices have their own rebuild).
- **Pressure** (`CAI_UpdateZones`): decays by `Zone.Decay` (0.9) per think step; log every `LogEvery` seconds
  `ZONES t=35 Z0:704/1300 Z1:33/70 (pressure/total)`.
- **Zone modules**: trigger `Zone = "Z0", Damage = n` fires when the zone's undecayed total has grown by n since the
  module last went in (log `MODULE Z0face trigger=zone:Z0=300`); with `Repeat`/`Cooldown` again while the zone keeps
  being hit.

Test: `.dev/tools/tests/t_zones.lua`.

### Posture

For plans with `FortSockets` (`CAI_UpdatePosture`, every think step before the targets). Scores
(`CAI_PostureScores`, `Strategy.Posture`):
- **Pressure:** `Base` (3), the default.
- **AntiArtillery / AntiSniper / AntiAir:** the threat (`st.threat`, shots and hits, decaying) of the posture's
  `Threats` types plus `DeviceWeight` (2) per enemy device of those types (mortars; AP snipers, lasers, firebeams;
  missiles and rockets).
- **Siege:** the highest zone pressure / `SiegeScale` (50).
- **Punish:** 0.5 per enemy economy device beyond twice its weapons, plus `PunishRich` (4) while the AI has
  `RichMetal` or more.

The best posture is taken when it scores at least `Switch` (1.25) times the current one and the current one has held
`MinHold` (30) seconds (log `POSTURE Pressure->AntiArtillery t=35 scores=Pressure:3,AntiArtillery:8.66`). Effects:
- **Boost:** the posture's target multipliers on the priority lists (e.g. AntiArtillery mortars x2, Punish mines and
  turbines x1.4).
- **Prefer:** the socket loadouts a socket swap tries first (Siege and Punish: laser, firebeam, cannon20mm; AntiAir:
  machine gun); logged in `SOCKET ... posture=Siege`.
- **Modules:** trigger `Postures = { "Siege", "Punish" }` fires while the AI holds one of them.

Test: `.dev/tools/tests/t_posture.lua`.

## Custom build plan variants per map

- Plans live in `fortplans/<Map>/` (Forts removes foreign files from `data/maps`).
- The map is identified by file name or by the signature of the game's plan (position + action count, optionally reactor count); maps sharing the game's plans are told apart by `FortPositions`: where `OffsetFort`/`MirrorFort` put the game plan's FortPos (2v6 Vanilla, [maps/2v6-vanilla.md](maps/2v6-vanilla.md)).
  Plans of other mods can be listed as originals by full path; Vanilla knows the `weapon_pack` mid plans (ToGAF1, ToGWM2).
- One plan is chosen deterministically per match (game random or `teamId`) and shifted into the coordinates of the game's plan; the game then mirrors/offsets it as usual.
- `"original"` in the plan list keeps the game's own plan.
- Supported maps: **Abyss**, **Vanilla** (mid fort, also applies to Penguin, Caverns, …), **VanillaLong** (2v2, upper platform).
- Per-map strategy overrides (`Maps[<Map>].Strategy`), e.g. a slower start on wide maps.

- How the swap works: at initialisation (the only time `dofile` is allowed) `ai/ai.lua` preloads all custom plans and
  all `Originals`. The game then calls `OffsetFort`/`MirrorFort` (adapting its plan to the real fort, using the
  FortPos of *its* plan) and `Load`; on the first call the mod identifies the map from the game's plan (FortPos +
  action count, optionally `ReactorsPerSide`), chooses a plan (`GetRandomInteger` or `Force`), shifts it by
  (FortPos of the game's plan - FortPos of the custom plan) and inserts it; the game then transforms it as usual.
  Custom plans must therefore be in the coordinate frame of the game's plan (same header).
- Template maps without their own `fort-*.lua` (Vanilla, Vanilla 2v2) use the shared folders
  `data/ai/forts/<type>/<mid|long>/` (also Penguin, Caverns, MP 1v3 2, Rhino Vs Tiger, Up & Down, ...): `OriginalsDir`
  points there and the signature applies to every map using those plans (no `ReactorsPerSide` then).
- The assist AI (team 1 with a player) has no game plan and never gets a custom plan; forts with an unknown signature
  keep their original plan.

## Assist-AI mode

If a player takes over the AI as an anti-air assistant, FORT 9000 deactivates itself and restores all changed values.

## Forts Lua environment

A Lua 5.1 sandbox: no `io`, `os`, `require`, `package`, `loadstring`, `loadfile`, `rawget`, `rawset` (avoid
metatables); `dofile` only during initialisation. Never use the identifier `L` (LuaPlus reads `L"..."` as a wide
string: syntax error). When the mod's `ai/ai.lua` runs, `teamId` and the engine functions (`CreateLink`, ...) do not
exist yet: everything engine-related happens in `Load()`. `GetMapFilename` does not exist in the AI environment.
`ScheduleCall` comes from `scripts/core.lua` (available to the AI, not to the mod's `script.lua`, which uses
`Update(frame)`); scheduled functions must be global. The built-in AI (`data/ai/ai.lua`) does one build step per
`UpdateAI`, puts failed actions into `data.Rebuild` and builds nothing new while a rebuild fails (hence the safety
valves); it attacks only in build pauses unless `difficulty >= data.HardThreshold` (0.75; the mod sets 0);
`EnableHumanAssist()` is called after `Load`.

## Architecture

```
fort9000dev/              (git repo; publish.py copies the non-dot entries to fort9000/)
├── mod.lua                 Mod manifest
├── displayname.lua         Display name (EN/DE)
├── script.lua              Recorder (mod script, always runs)
├── ai/
│   ├── ai.lua              AI extension (runs AFTER data/ai/ai.lua)
│   ├── strategy.lua        Trained parameters (generated by train.py)
│   ├── strategy_previous.lua   Previous version
│   └── fortplans.lua       Maps, plan lists, per-map strategies
├── fortplans/<Map>/        Custom build plan variants
├── preview.jpg, LICENSE    Workshop preview image, licence
├── .claude/                CLAUDE.md, project skills
├── .github/                README.md
└── .dev/                   Development only (dot folders are not uploaded to the Workshop)
    ├── SPEC.md, docs/      Specification (index, topics, maps/, history/)
    └── tools/
        ├── train.py                Collect + train
        ├── fortgen/                Plan generator, rule checks (rules.py) and utilities
        ├── tests/                  Lua tests (run_tests.sh)
        ├── logs/                   Archived match logs (not in repo)
        └── _alt/                   Backups (not in repo)
```

## Load order and extension principle

Forts executes the mod's `ai/ai.lua` **after** the built-in AI. The mod does not overwrite files but **wraps** functions of the built-in AI (`Load`, `OffsetFort`, `MirrorFort`, `OnWeaponFired`, `OnDeviceHit`, `OnDeviceDestroyed`, `OnGameResult`, `EnableHumanAssist`): the original function is saved, called, and extended with custom logic.

## AI flow

```
Initialisation (dofile allowed)
  ├─ load strategy.lua, fill missing values with defaults
  ├─ load fortplans.lua
  └─ preload all custom and original plans
Game start
  ├─ OffsetFort / MirrorFort / Load → CAI_TrySwapPlan (once):
  │     identify map → merge map strategy → choose plan → shift → insert
  ├─ Load → CAI_Init, tempo, fire control, build logging, start think loop
Ongoing
  ├─ CAI_Think (every ThinkInterval s): threat decay, safety valves, targets, aggression, anti-air
  ├─ CAI_FireTick (every Fire.Interval s): fire weapons round-robin
  ├─ CAI_ProbeTick (only with Probe set, after the plan): one device attempt per Probe.Interval s
  └─ Events: OnWeaponFired / OnDeviceHit / OnDeviceDestroyed → threat, statistics
Game end
  └─ OnGameResult → [CAI] END with kills / lost / enemyShots
```

## Configuration reference

**`strategy.lua`** (excerpt): `ThinkInterval`, `ThreatWeight/Half/Decay/PerShot/PerHit/PerReactorHit`, `EarlySeconds`, `LateSeconds`, `Aggression{Early,Mid,Late}`, `AggressionExclude`, `RichMetal/RichBoost`, `PoorMetal/PoorEnergy/PoorFactor`, `IndirectThreatTypes`, `AntiAirThreatShots`, `AntiAirBoostMax`, `RebuildGiveUpSeconds`, `BuildSkipSeconds`, `BuildSkipMinMetal`, `Fire{…}`, `Tempo{…}`, `TargetValue{Heavy,Small}`.

**`fortplans.lua`:** per map `Originals` (file names relative to `OriginalsDir`, or full paths), `OriginalsDir`, `ReactorsPerSide`, `FortPositions`, `Plans`, `Strategy`; global `Force` (force a plan, for testing) and `Probe` (CS_UNSTABLE probe, [debugging.md](debugging.md): `At`, `Devices`, `LinkT`, `Materials`, `MaxAngle`, `Interval`, `Hold`, `Max`, `Box`; for testing, never commit it switched on).

## Installation and usage

1. Clone the repo as `fort9000dev` into `<Steam>/steamapps/common/Forts/data/mods/` (the AI loads its files from `mods/fort9000dev/`).
2. Enable the mod *FORT 9000 AI DEV* in the game (not together with the published *FORT 9000 AI*; [publishing.md](publishing.md)).
3. Play matches or watch replays.
4. Run `py .dev/tools/train.py` (requires Python 3) – updates `ai/strategy.lua`.
5. Tests: `.dev/tools/tests/run_tests.sh` (Lua, via `LuaPlusC.exe`).
