# Stalactites (1v1 and 2v2): hanging forts

## Map

- `maps/Stalactites 1v1` (one fort per side) and `maps/Stalactites` (2v2, two per side; display name "Stalactites
  2v2"). No fort files of their own: `FortGroups` points to the game's shared **hanging** plans
  `ai/forts/hanging/long/fort-t1f1-TemplateHang-1/-2/-3.lua`. TemplateHang-1 was recorded on Stalactites 1v1 (FortPos
  (-2500, -1350)); -2 and -3 come from other maps, the game moves any of them onto any hanging fort.
- The same plans are used by Caverns (top forts), Up & Down (and 3v3), Rhino Vs Tiger, MP 1v3 2, Ziggurat 4v4,
  Dueling Vipers 4v4, Hellmouth 3v3 and the high forts of Stalactites 4v4: `fortplans.lua` tells Stalactites apart by
  `FortPositions` (fort 1 at (-2500, -1350), the 2v2 fort 2 at (-4100, -150), team 2 mirrored at +2500 / +4100).
- Plan frame (team 1, enemy to the right, y down). The fort **hangs** from a stalactite, x -3150..-2500:
  - underside at y -1350, the starting fort's six foundations x -3000..-2500;
  - mine pocket inside the rock above it: floor y -1500, roof up to -1750, open to the front. TemplateHang-1 uses the
    sites x -2823 / -2951 / -3079, TemplateHang-2 a fourth at -2696 between the starting fort's pocket posts;
  - reactor centred on its strut (153-90154, (-2799, -998)), box x -2844..-2754, y -1083..-913;
  - the starting machine gun on strut 162-157 (y -897) fires through the door 161-162 (x -2503, y -997..-897);
  - nothing below the fort (the abyss to the map's edge), the back wall slopes away from (-3150, -1350) to
    (-3500, -780) and (-4100, -450), the cave ceiling between the forts is at y -2000..-2600 (mortar arcs hit it).
  - 5000 between the fronts. The 2v2 fort 2 is the same starting fort 1600 back and 1200 lower: in the plan frame the
    back wall of fort 1 lies in front of it above y -1650 (`fwe_frame` lays both spots over the plan frame).

## Plans (`.dev/tools/fortgen/gen_hang.py`)

`gen_hang.py` adds the map and its variants to `gen_fort` and runs `gen_fort.main()`, so `gen_fort.py` itself is
unchanged: `py gen_hang.py --out <dir>`; `py gen_hang.py physics <plans> --map Stalactites` for `physics.py check`.
What a hanging fort needs from the generator:
- **Support from above** (`hanging`, with `require_support`): a cell needs both *top* corners held and is built
  after the cells it hangs from (`filter_supported_hanging`, patched onto `gen_fort.Plan`). With the standing rule
  every cell was dropped; without any rule the economy plan's gallery grew sideways off one cell (sag 200, struts
  240-319 long refused in `physics.py`).
- Foundations on the underside are created **only straight up from the node below them**, which is built first
  (`ensure_node_hanging`, patched onto `gen_fort.Plan`); the second row is -1200 (not the starting fort's -1198) so
  those posts are 150 (StandardMaxLength). gen_fort's `found_from_below` alone fell back to the neighbour beside: the
  first Stalactites-3 match (01.11.2026) refused the back foundation (-3100, -1350), created along the rock from the
  starting fort's (-3000, -1350), with CS_OBSTRUCTION, and the AI stuck at plan action 12 (the back block hangs on
  it). `run_tests.sh` checks every Stalactites plan for this ("Stalactites foundations built from below").
- Batteries and stores take slots high in the back block first (`eco_slots`): on the lowest free floors the back
  column was built up from the gallery and could not be closed to the underside.

Shape: a back block (x -3100..-2900, tech and eco), a front column (x -2503..-2368, weapons) in front of the
starting fort's front post, two 130-high storeys below the starting fort and a turbine gallery at the bottom
(-637..-507, background bracing, two stacked sandbags in its front cell). The front column is 135 wide: in a 100-wide
one a sniper's body fills the cell and `split_doors` cannot cut its door short. Front cells by floor: -1200 armour
(its front is slanted from node 132, no short door fits; it shields the anchor row), -1098 / -997 machine guns (100
high: full doors), -897 the starting machine gun's lane, -767 / -637 snipers or the laser behind two short doors.

**Deep fort** (plans 1 and 3, `_S_DEEP`): four heavy or tall front weapons need four storeys of 125+, so below the
starting fort come four 135-high storeys (-897..-762..-627..-492..-357) and the gallery (-357..-222). 135, not 130: a
cannon's door cut to its shot (92.5) left an armour piece of exactly 37.5 (StandardMinLength), refused in `physics.py`
once the fort sagged. Cannons, 20mm cannons and rockets stand in the cell *behind* the front column (x -2653..-2503,
150 wide, LinkT 0.2 / 0.4) and fire through the front cell, their lane: in the 135-wide front cell a cannon's body
filled the cell and its door could not be split. The second door layer only on every other row: on all four rows the
outer doors hanging off the front post x -2368 took its armour to 0.78-0.89 (and the ties between stacked outer doors
were 36-37 long, refused); on two rows 0.62-0.64. The munitions plant / armoury (170 high) stand on a back-block floor
through the storey above (`clear_boxes`). The gallery's two 75-wide cells are built right after the first turbine
(`_S_GALLERY_NARROW`): left to the final pass, their struts were squeezed to 25-33 by then.

**Smoke launcher perch** (plan 3, `_S_PERCH`): a lobbed weapon needs open air above it, which a hanging fort has only
in front of its front column: a 108-wide cell hung from the front column's nodes at x -2368 in the storey -897..-762
(wooden floor, door roof, door in front, background diagonal and a background hanger up to (-2368, -997), which the
starting machine gun fires through). The front cell behind it stays empty (the perch is in its line of fire); its front
x -2260 is off the grid (a grid node at -2268 would not be created by the `struts` step). The front cell -762 is built
first (`build` step); without it the perch failed and the launcher fell back to a cell under the starting fort, whose
arc turned the starting fort's front post 140-158 into background bracing.

**Hub** (every plan, `_S_HUB` as `footing`, the player's Vanilla idea): a node (-2545, -1175) inside the starting
fort's two front storeys with background spokes up to the underside foundations 131 (-2500, -1350) and 142
(-2600, -1350) and to the front post's nodes 140, 158, 161, 141, 151, 155 around it. The front column hangs on the
starting fort's front post 131-140-158-161-162; its piece 140-158 was the peak of every plan (0.46-0.71). With the hub
the load goes up to the rock directly: rockets 0.71 -> 0.60, miniguns 0.46 -> 0.33 (cannons stay at 0.72: their peak is
the deep front post's door armour). A further brace from the hub to the front column's top node (-2368, -1200)
changed nothing.

**Shield of the anchor storey and the mines** (every plan, `_S_SHIELD`, right after the first mine step, with the top
front cell built first): a player cuts a hanging fort off the rock, and the mines in the pocket were open to the front.
- The pocket mouth (x -2500, y -1650..-1500, the mines' only opening) armour: the starting fort's post 134-135 and a
  new foundation on the pocket roof's edge (-2500, -1650).
- The starting fort's front post 133-132 (x -2400, the storey under the pocket floor) armour.
- Two solid wood layers in front (x -2320, -2280, triangulated) from y -1590 (in front of the pocket mouth) down to
  y -1200; the first is braced back to the pocket wall's foundation (-2500, -1650). Only rock edges decorated
  `foundations` in the `.fwe` take foundations (`fwe.read`, vertex decoration): the stalactite's underside, pocket
  floor and pocket roof do, the rock lip over the mouth (`rocks01`) does not; the first version's lip foundation
  (-2320, -1686) was refused with CS_OBSTRUCTION in the match below.
- Nothing fires in these rows (the top front cell is armour, the first weapon row is -1098). Below y -1200 every front
  row holds a weapon, a fire lane or door layers, so solid woodspam there would block a shot: none (the only empty
  front row, Stalactites-2's -997, was left as it is).

| Plan | Idea |
|---|---|
| Stalactites-1 cannons | early sniper (-997), workshop, munitions plant; 20mm cannons (-627, -357) and cannons (-762, -492, two door layers) behind the front column, a machine gun -> minigun; deep fort |
| Stalactites-2 laser | workshop, factory, laser and sniper (-> AP sniper) behind the front column below the starting fort, minigun |
| Stalactites-3 rockets | armoury, two EMP rockets -> rockets (-627, -492), smoke launcher on the perch, two machine guns -> miniguns; late the munitions plant (opened by the armoury) and a cannon (-357); deep fort |
| Stalactites-4 swarm | a swarm rush (since 02.11.2026: one mine, workshop, spotter sniper, the launchers' background cover, the first launcher hidden, then the portals (the surprise, the user); the economy after it): two inverted swarm launchers (`missileinv` -> warheads `missile2inv`) on the mine pocket's roof over the two right mine sites, firing down into a portal that sends them out of a second portal in front of the shield; two plain snipers as spotters (no AP upgrade: an AP sniper cannot spot), two machine guns (one -> minigun), five mines (replaced plan 4 "miniguns" on 02.11.2026: the user: only AP snipers and miniguns win no match) |

Checked 01.11.2026: `validate()` and `rules.py` 0 errors (expected warnings: a diagonal in the upgrade centre's box,
and in plan 1 the diagonal of the cell behind each cannon inside its box), tech hidden when placed, turbine wind clear
with the terrain of both 2v2 spots. `physics.py` (with hub and shield): Stalactites-1 STANDS (0.72, sag 57), -2 STANDS
(0.47, sag 46), -3 WEAK by its sag only (0.60, sag 61), -4 STANDS (0.33, sag 33), nothing refused. The posts hanging straight down from the starting fort's bottom are reported
UNBRACED for a few actions, harmless when hanging. Not yet tested in a match.

**Lines of fire built late** (`clear_recent_blockers`, final pass for hanging plans): a solid strut in a direct-fire
weapon's line of fire (its barrel height ±10, up to 420 ahead) that the plan builds within `SWAP_WINDOW` actions before
the weapon becomes background bracing (armour: a door). `rules.py` takes such a strut as recessed by the game when the
weapon is placed, but a strut still under construction is not: in Stalactites-3 the post x -2503 between each EMP
rocket and its lane was built 3 actions before the rocket, stayed solid, and neither rocket fired once.

**Doors for sag** (`door_sag` 25, `door_span` patched for hanging plans): the doors reach 25 higher than the shot
needs. The front column hangs further from the rock than the cell behind it and sags more: in the second
Stalactites-3 match the cannon (-2653, -357) behind its lane never fired, its shot hit the armour above its door (cut
to the shot +- 22.5). In the 135-high rows of the deep plans this gives full doors; the outer door layers of stacked
rows are then tied by armour, which `clear_recent_blockers` also clears where a row's layer is skipped (struts built
after a weapon in its line of fire are never recessed). Peak stress after the change: Stalactites-1 0.47, -3 0.48
(sag 61, WEAK by sag only).

**Metal out of the weapons' bodies, starting machine gun sold** (02.11.2026): every front-column weapon was refused with `CS_UNSTABLE` because the door post x -2368 reached into its body (placing a weapon recesses only wood bracing; probe and player, [building-rules.md](../building-rules.md)). `fit_weapon_bodies` now moves them back on their struts: cannons LinkT 0.20 -> 0.08, 20mm cannons -> 0.12, snipers / AP snipers -> 0.10-0.11 (the body still ends at the door). Every plan sells the starting machine gun first (`sell:machinegun`, `orig_devices` strut 157-162): the front column in front of it took its line of fire (the grid rebuilds its door 161-162 as wood). physics.py all STANDS (0.33-0.55, sag 32-49), rules 0 errors.

**Plan 3: economy before the munitions plant** (02.11.2026): the turbine2 upgrades, battery, mine and mine2 upgrades now come before the munitions plant (800 metal) and the cannon; same 282 actions, physics STANDS (0.55, sag 49).

**Background skeleton** (`skeleton`, `background_skeleton`, every plan): in the fourth match the player cut the
starting fort's bottom storey (y -997..-897) from the front post to the back block within 1.6 s and everything below
fell. Background bracing cannot be shot, so the fort must hang on it alone once every foreground strut of a storey is
cut. Every cell (two posts side by side between the same floors) gets both diagonals as background bracing (a
foreground diagonal is made background, the free one added right after the cell's last strut); the starting fort is a
zigzag truss without posts, so across its storeys (`skeleton_levels` -1275 / -1150 / -1047 / -947) up to 8 background
hangers between nodes the plan can name are added, near-vertical first and spread over the width (struts between
starting-fort nodes after the hub, which stays the first step). Left out: device boxes (also the starting fort's,
from the .spr), every direct-fire weapon's line of fire (barrel height +- 15, 420 ahead) and `skeleton_keepout` (the
reactor, the starting machine gun's cell). 25-37 diagonals added and 13-22 made background per plan.

`py gen_hang.py cut <plans>` (in `run_tests.sh`): the plan is built in physics.py, every foreground strut through a
height is removed (9 heights, -1275 .. -290) and the rest settled. Before the skeleton Stalactites-3 fell at
-1275 / -1150 / -1047 (the reactor with it) and at -947 (17 devices: the match's loss exactly); now all four plans
hold at every height. It also stiffened the forts: Stalactites-1 STANDS 0.43 (sag 36), -2 0.35 (32), -3 0.44 (43, was
WEAK by sag), -4 0.56 (35).

**Swarm missiles through a portal** (plan 4, 02.11.2026, the player's layout of the 2v2 match that day): swarm
launchers need a workshop (warheads the upgrade centre), stand on the ground only, and fire only at a target a plain
sniper paints (`RequiresSpotterToFire`; sniper SpotterFactor 1, AP sniper 0). The inverted ones hang from a roof and
fire straight down. The pocket's roof (y -1650) is flat from x -3100 to the mouth at -2500, foundations only on
x -2700..-2500. The launchers stand at x -2696.12 / -2568.52 (the player's spots, over mine sites 4 and 5; both mines
stay below). Entry portal: strut (-2705, -1578)->(-2555, -1578), held only by background bracing (the missiles pass it)
from the mouth post 134-135, a node (-2632, -1600) and the roof foundation (-2632, -1650) straight above it. Exit
portal: upright (-2210, -1500)->(-2210, -1630) in front of the shield's outer wood layer, nothing in front of it.
`CONNECT` (the base AI's ConnectPortals, rebuilt with its struts) links entry A-B to exit A-B. Assumed: a portal maps
its A->B onto the destination's A->B keeping the crossing side, so a missile falling through west->east leaves
lower->upper to the right: **confirmed** in the fifth test match (02.11.2026, the player saw the missiles fly to the
enemy). Risk: enemy shots entering the exit portal come out under the launchers.
The portal material is packed (`dlc1_portal.pack`): physics.py assumes armour values. Generator steps `("ground",
[(device, (x, y))])` and `("connect", [(A, B, dest A, dest B)])` (gen_fort). Rules 0 errors, physics STANDS (0.31,
sag 35), all tests pass.

**Swarm extension, mine guard, plan 4's cannon** (02.11.2026, the user): plans 1-3 end with the swarm launchers
(`_S_SWARM_LATE`): a plain spotter sniper in the starting machine gun's old fire lane (front cell -997..-897, pinned by
`weapon_cells` + a build step; left to the generator it took the slanted top front cell with armour in its body), the
cover, the hidden launcher, a battery, the portals, the mine guard, the second launcher, both warheads (plan 3 gets
the workshop for it). The mine guard (`_S_MINE_GUARD`, plan 4 after its first warhead): two sandbags on the floor in
front of the pocket mouth (struts 134-133 and 133-(-2320, -1500)) and the shield's inner post over the mouth armour.
Plan 4 then grows down: munitions plant on the back block's floor -637, a storey under the gallery's front
(-507..-372, rows + -372) and a cannon in its front cell behind two doors (a node (-2260, -507) for the outer door
layer). All four: rules 0 errors, physics STANDS (0.35-0.54, sag 33-50), every CONNECT points at the other portal
after the renumbering, tests pass.

## Stalactites-5, Bastion

The user, 13.11.2026: Vanilla-8's reactive fort for Stalactites. Plan 4's shallow frame (two 130-high storeys under the
starting fort, the gallery, a storey under the gallery's front), one sniper first, every other weapon place an empty
socket in the front column that a module fills (posture, drawn tech branch, storage); the AI's socket, zone, posture,
volley, strip and rebuild-hold code is the same as on Vanilla. Not played yet.

| Socket | Cell (front column x -2503..-2368) | What |
|---|---|---|
| A1 | -1200..-1098 | anti-air machine gun (module `antiair`: enemy missiles, rockets or mortars, or the AntiAir / AntiArtillery posture) |
| B1 | -1098..-997 | the sniper, plan action ~28; never a heavy weapon: the reactor is ~360 away, a lost cannon does 150 to devices within 400 |
| A2 | -997..-897 | the starting machine gun's lane: a second anti-air gun against three or more missile launchers (`antiair2`) |
| B2 | -897..-767 | second heavy weapon (`heavy2`: 20mm, laser, firebeam; no cannon, ~370 from the reactor); a buzzsaw while no plant stands |
| C1 | -767..-637 | first heavy weapon (`heavy1`, as soon as the drawn plant stands), ~450 from the reactor |
| D1 | -507..-372 | third (`heavy5`, both others built, 300 metal over, 6000 energy), ~650 away |

- Every socket has two door layers (x -2368 and -2318); the doors cover every loadout and aim up (`door_loadouts`,
  `door_aim_up`; the lower 2v2 fort shoots ~10 degrees up at the upper one).
- Economy: three mines, sandbags in the gallery's front cell before the first turbine, three turbines in the plan, the
  fourth with the first heavy weapon (`turbine4`), upgrades one turbine at a time from 1500 energy (`turbine2a..c`,
  `turbine4up`), mine upgrades from 6000; `store2` at 380 s; `battery4/5` when the heavy weapons' shots outgrow the
  storage (named floors behind the reactor). Munitions plant (guns) or factory (beams) as soon as the store stands, the
  upgrade centre after the heavy weapons. Energy shield on the gallery's front post when the enemy has beams (`shield1`). Since 14.11.2026 also on the strip's
  slanted strut 151-155 between B1 and the reactor (`shieldB1`, same trigger): B1's row (y -997) lines up with the
  reactor (y -998), and in the second match the enemy's lasers went through B1's door, the sniper and the wood behind it
  into the reactor. The wooden diagonal 158-155 nearer B1 would be in the sniper's body box (rebuild refused); the
  strip skips a strut that is neither armour nor wood.
- Zones: Z0 the shield in front of the anchor row (the crumple zone; `Z0shield` adds a third wood layer at x -2240 after
  300 damage, three times), Z1 the socket front, Z2 the gallery, Z3 the neck (what a player cuts), Z4 the back block's
  lower part. Front strip: the starting fort's slanted armour 151-155 and 155-157 between reactor and front post (the
  front post keeps armour and door in both storeys).
- No mortar nest (the ceiling).
- Opening cost: about 565 metal of struts before the first sniper (material table: wood 0.1, armour 1.8, door 2.0 per
  unit; Vanilla-8 about 410 the same way). `metal_late` builds the top front cell's slanted armour and A1's door as wood
  until the first turbine (they were ~480 of the first ~1000). The shield after the first mine stays as in every plan.

Generator changes for it (all switched on in this variant only; plans 1-4 and the other maps are written byte for byte as
before): modules with `"after": "end"` (generator.md); `generate_hanging` carries the modules' snapshot points through
the hanging passes (skeleton, outer doors, blockers) and counts their `Requires` again, and runs the module swaps again
on the skeleton's diagonals (the buzzsaw's two door-layer diagonals become doors); `outer_door_rows` (an outer-door tie
across a socket row is a door), `outer_bg_y` (the C1-D1 tie in front of the gallery is background: it took the turbines'
wind), `door_layer_snap` (C1's outer door reuses B2's bottom node instead of being left out), `skeleton_braced_first` (a
skeleton hanger nearly in line with the strut its node was created by waits for the node's next strut: the back block's
corner (-2925, -897) swung 33 and the 75-wide cells beside it were refused at 35), `metal_late`. Also fixed: since
51b6eb3 `place_eco_slot` read node ids before the cell was built, so `gen_hang.py` stopped with a TypeError.

Checked: rules.py 0 errors and 0 warnings for the plan and all 20 modules, physics.py STANDS (max stress 0.41, sag 32),
cut test 0 falls, foundations from below. `run_tests.sh` checks all of it and that `gen_hang.py` still writes the five
installed plans.

To watch in the first matches: whether the front column accepts the heavy weapons at LinkT 0.08 (cannon) / 0.12 (B2)
without `CS_UNSTABLE` (the 2v2 refusals of 01.11.2026 came before "metal out of the bodies"); the plant's time (plan
action ~201, Vanilla-8 ~171); blast damage to the reactor from B2; whether the gallery's turbines keep their wind with
the shield in front.

**First match (13.11.2026, 2v2, all Bastion, row in the table below):** the front column took every heavy weapon. Weak
point: the gallery's four turbines stand in one row at one height, and a cannon shell (it passes doors and armour) took
all four in one shot on both losing forts; with no wind the side could not pay its shots and lost.

### Sandbags between B1 and the reactor (15.11.2026, not played yet)

The user's 1v1 against Stalactites-5 (7.1 min, the user won): one cannon shell went through B1's front door, the sniper
and on into the reactor in the same frame, the reactor at full health before. B1's row is the reactor's row (y -997 /
-998), and a cannon shell passes armour and doors (momentum 16 x 6000 = 96000, `MomentumThreshold` Penetrate 4000):
no strut on that row stops it, only devices take damage out of it (`shieldB1` is against beams; shells destroy shields).
Now two stacked sandbags (300 each, 300 energy, no metal) stand between them, built right after the workshop: the lower
one on the starting fort's floor 161-155 (x -2573), the upper one on a new shelf at y -1047 (x -2576), the shelf hung
on background bracing from 155 and from the front post's ends 158 and 161. Both clear of the sniper's body (back edge
x -2519). Rules 0 errors / 0 warnings, physics STANDS (max stress 0.48, sag 48), cut test 0 falls; run_tests checks
both. `gen_fort`'s sandbag slots now count only their own sandbags (the pair behind B1 had shifted the gallery's).
Also in that match: the AI built no heavy weapon in 7 minutes (metal 30-490 all along); the user's two cannons stood at
309 and 395 s.

### First match of the sniper nest: second diagonal under the mouth (15.11.2026, not played yet)

AI 2v2, all four Stalactites-5 (log_20261115-154610, second match in the log): side 2 won at 31.5 min. The nest worked:
snipers on 134-133 built at 18-19 s, rebuilt at 165 s and 384-467 s; no B1 shot reached a reactor; T101's reactor
fell only at 857 s (two hits from T202's 20mm cannon, its "top" band), T201's at 1892 s, side 2 lost none.
HeavyHold again 355-480 s. What decided it: from ~720 s side 1 had no sniper. The rebuilt sniper on 134-133 was
refused with `CS_UNSTABLE` (T101 720 s, T201 later) and given up after 120 s; the `UNSTABLE` line: mouth node 133 sank
11 (`N133 sag=11`, strain 0.99..1.04, 132-134 bracing at 0.44). No metal in its body: the whole front column (down to
y -372) hangs on 133, and it sank as the fort grew (rebuilds still worked at sag 7 and 10). Side 2's mirrored forts
rebuilt theirs at 1030 and 1067 s, so it is marginal.
- Fix: a second diagonal 131-133 (bracing, (-2500, -1350)-(-2400.17, -1498.31)) in the anchor cell under the floor,
  the nest's first strut. physics.py: 133 sinks 8.2 instead of 11.7 (the model matched the game's 11; LinkT 0.45
  instead of 0.60 changes nothing, the sniper is light; there is no rock to anchor to: the lip over the mouth takes
  no foundations). Rules 0/0, physics STANDS (0.59 on A2's door), cut test 0 falls; run_tests checks the diagonal.

### The sniper in front of the mines, B1 metal and wood (15.11.2026)

The user's idea after the second 2v2: the sniper not in front of the reactor but in front of the mines; in front of the
reactor metal and wood spam protects it best. Shells aimed at the sniper went on along its row into the reactor (1v1
and both 2v2 of 15.11.); now they end in the mine pocket (mines 150 HP, cheap).
- The sniper's nest (`_SB_NEST`, the plan's first step): the mine pocket's mouth floor, the starting fort's strut 134-133
  ((-2500, -1500)-(-2400.17, -1498.31)), the sniper at LinkT 0.60 (`weapon_struts`; body x -2470..-2330, clear of the
  mouth's armour post x -2500); its door the shield's first layer x -2320 (-1590..-1500, now a door), its roof the
  slanted strut (-2320, -1590)-(-2500, -1650), the diagonal to 133 background (in its line of fire). The pocket shield
  (`_SB_SHIELD`, the variant's own `shield`) names that post as a door too, so it is not rewritten. Its second door
  x -2280 (-1590..-1500) with the other second doors after the store (`_SB_NEST_OUTER`).
- B1 (-1098..-997): no weapon, no socket; its armour front and two wood layers at x -2318 and -2268, each braced
  (`_SB_B1_SPAM`, right after the workshop). Nothing in that row opens a door or draws a shot onto the reactor. Shells
  still pass armour and wood (momentum 96000), but no device there gives the enemy a target in the reactor's row.
  `shieldB1` (on 151-155, against beams) stays.
- gen_fort: `weapon_struts` and `device_on` take starting-fort nodes outside the grid; `struts_grid_create` (Bastion
  only) lets a "struts" step create an unbuilt grid point from A (B1's layer at x -2268).
- Sniper at 651 metal into the plan (740 before), the store at ~6530 (6256; nest and wood ~270). Rules 0 errors /
  0 warnings, physics STANDS (max stress 0.58 on A2's front door, which now also carries B1's wood), cut test 0 falls.
  run_tests checks the sniper on 134-133, no weapon in B1 and B1's three struts. Stalactites-1 to -4 unchanged.

### Second AI 2v2 of 15.11.2026: HeavyHold works, the B1 sandbags removed (not played yet)

log_20261115-141235, all four Stalactites-5, side 1 won at 14.5 min without losing a reactor. HeavyHold worked on all
four forts (`HEAVY_HOLD on` at 355-365 s, off at 420-435 s with 750-880 metal): heavy weapons placed at 428-456 s
(529 s before), built 536-566 s (~650 s). Side 2 lost both reactors along B1's row (685 s: T201's cannon volley
through the sniper and the floor sandbag; 872 s: T102). Three findings:
- `shieldB1` failed on both side-2 forts (`CS_OBSTRUCTION`; `KEEPSHIELD ... backbracing->shield` refused): the floor
  sandbag behind B1 (155-161, LinkT 0.3, box x -2613..-2533) reached over the strip strut 151-155 near node 155 and
  the game recessed it to background bracing. The same error is in the first 2v2 of 15.11.
- The shelf sandbag (-1047) and the third one (154-155) were refused with `CS_UNSTABLE` on all four forts (the shelf one
  built late on T202 only).
- One sandbag cannot save the reactor anyway: 700 - 50 (sniper) - 300 = 350 > 100. The sniper stands against its door
  ("weapons forward", LinkT 0.10), so behind it there is room for one sandbag only (x -2603..-2519; a second one at the
  rules' clearance of 117 from the sniper's body would reach over 151-155).

So all sandbags behind B1 and the shelf struts are gone again (the plan as before 15.11. there); run_tests checks that
no device stands on 155-161. B1's row (the reactor's row) stays the weak point against shells. `device_on` keeps the
starting-fort node fallback (unused now).

### AI 2v2 of 15.11.2026: heavy hold, third sandbag (not played yet)

log_20261115-132755, all four forts Stalactites-5, side 2 won at 18.6 min. The new order worked: mines at 88-117 s
(were 210-257), stores at 263-273 s (were 340-400), plants at 363-374 s (were 490-560). The first heavy weapons still
only at 615-623 s:
- heavy1 has `Afford`: it waits for 80 % of its price, but the plan went on spending every bit of metal until its end
  (T101 at 470 s); the laser was placed at 529 s and took 120 s to build (`BuildTimeComplete`). Then T101 sat on full
  metal and energy from ~590 to 650 s. New in ai.lua, `CAI_Defaults.HeavyHold`: while no heavy weapon stands and a heavy
  module waits only for its price, the plan's new nodes and devices wait (links, mines, turbines, stores, batteries and
  module actions go on, as do rebuilds); 120 s at most, then 30 s free. Logs `HEAVY_HOLD on/free/off`. Test
  `t_heavyhold.lua`.
- The match turned on one shot: T202's first heavy cannon shot (626 s) went through T201's B1 sniper (50 HP) and the
  lower sandbag (300), and the 350 left killed the reactor at full health (`devices/reactor.lua`: 100 HP); its blast
  took the stores and the battery. Now a third sandbag on the reactor's floor 154-155 (x -2673, clear of the armour
  strut 155-151 by ~5): 700 - 50 - 300 - 300 = 50 on the lower half of the row. The upper half (above the shelf at
  -1047) still has one sandbag. Node 154 is not named by the base plan: `spr_nodes`, and `device_on` in gen_fort now
  takes a starting-fort node where the grid point there is not built.

`CS_OCCUPIED` on a device is the game's "not enough resources" (see ai.md), not a placement fault.

### Mines earlier, second doors after the store (15.11.2026, not played yet)

Why the AI had no heavy weapon after 7 minutes: every heavy weapon is a module that needs a plant, and the plant waits
for the store (`built = "store"`). In four Stalactites-5 logs (13.-15.11.) the store stood at ~340-400 s, the plant at ~490-560 s
and the first cannon at ~630 s; the user's cannons stood at ~310 s. Metal was the limit, not energy (the energy stood
at its 5000 cap for long stretches from ~185 s). Before the store the plan spent ~8000 metal; two items of it held the
store back:
- the second and third mine (+4 metal/s each) came only at 225-257 s, after the workshop, the gallery front and the
  first turbine (~4700 metal into the plan);
- the second door layer (the `door_layers` mark: outer doors of A1, B1, A2, B2 and C1's door column, 1760 metal) came
  before the back block and the store.

Now the two mines follow the first mine (after the shield's steps, before the workshop: ~2150 / 2450 metal into the
plan) and the mark follows the battery and the store, which now come at ~6250 metal instead of ~8000. The plant
modules' `after` is 12 (right after the store). The buzzsaw module now waits for B2's outer door, i.e. until after the
store (requires 205, was 133). Price: the sniper's second door (against an AP sniper) comes later. Stalactites-1 to -4
unchanged. Rules 0 errors / 0 warnings, physics STANDS (max stress 0.46, sag 45), cut test 0 falls; run_tests checks
the order (three mines before the workshop, the store before the first door at x -2318).

The plant's first `CS_OCCUPIED` build error shows in every log and the plant is built anyway later: not the cause.

### Gallery with sandbags between the turbines (14.11.2026, not played yet)

In three of four matches the gallery decided it: one cannon shell took three or four turbines in the same frame. Why
(data/weapons/projectile_list.lua, devices/): the cannon shell does 700 damage, `DestroyShields = true` and is not
deflected by shields; a turbine has 105 hit points, a sandbag 300, and a shell that destroys a device flies on with the
rest. The gallery is the only storey with an open front (the wind), so all turbines stood in one horizontal row.
Every other storey's front is the weapon column with its doors: a turbine there gets no wind from the front.

Now the gallery's second cell (x -2753..-2653) is split like the front cell and holds two stacked sandbags (floor
-507 and half height -572), placed in the plan right before the second and third turbines. From the front: sandbags
(300), turbine x -2578 (105), sandbags (300), turbines x -2801 and -3050. A shell through the front loses 300 and 105
and is stopped with 295 by the middle sandbags: at most one turbine per shell (unless it comes through the band over
the sandbags, -623..-634). Three turbines instead of four: module `turbine4` and the upgrade `turbine2b` are gone,
`turbine2c` follows `turbine2a`, `turbine4up` follows `turbine2c`. Checked: rules 0 errors / 0 warnings (the wind of
both rear turbines included), physics STANDS (max stress 0.48, sag 50), cut test 0 falls; run_tests checks the order.

To watch: turbines lost per shell; whether three turbines carry the beams' energy.
First match (14.11.2026): pairs still went in one shot when the sandbags were worn by sniper fire (each pair: front
sandbag, turbine, middle sandbag, turbine; 810 > 700). The sandbags help only while they are whole.
Second match (14.11.2026): the three turbines lost at once (T101 1210 s, T201 2 at 1503 s) were beams, not shells: the
low T202's laser and firebeam volley rose ~9 degrees through D1's storey and the gallery floor into all three turbines
(beams pass devices; no sandbag was lost). `shield1` (the gallery post x -2503) stops that line, but a cannon shell
destroys shields: the post was rebuilt with the plan's material (background bracing, `MarkLinkForRebuild`) and became a
shield again only 3 s, then 143 s later (T101 at 30-70 metal); at 1210 s it stood as bracing. Now `CAI_KeepShields`
turns a fired module's shield strut that stands in another material back into a shield every think step
(`KEEPSHIELD`, `t_keepshields.lua`).

### Door trim (C1, D1; 14.11.2026)

The user's screenshot of a Stalactites fort: cannons behind tiny doors, several of them one behind the other in the line
of fire, each at barrel height with metal below; how big the doors may be depends on where the cannon must shoot.

**First version (zigzag, played once 14.11.2026, wrong):** the outer door became four slanted short doors stacked
*vertically* in one layer. The user: the tiny doors belong in a row towards the front, not above each other. The
match also showed that the AI saw a weapon in its socket once in 37 minutes (the real forts stand ~20 lower and ~20
further out than the plan; the box round the plan's pivot missed them) and that it closed the empty sockets' doors in
the first minutes, 15-100 metal a swap, when metal was shortest (one fort at 4).

**Now: three door columns in depth** (`gen_hang.door_columns`, cfg `door_columns`):
- The cell's front post (x -2368), its outer door (x -2318) and a new column (x -2268) are each cut at `split` into an
  upper door (the barrel line: C1 -767..-686, D1 -507..-421) and a lower piece of 49 (a door's least length), built as
  armour. A shot level or up passes three upper doors in a row; the lower pieces become doors only for shots aimed down.
- The cuts are held by background bracing (cannot be shot, stops no shot): the front post's to the cell's back floor
  corner, the outer column's level to it plus a diagonal in each panel between them (without them D1's outer block
  sagged 65 in physics.py), the new column's level to the outer one with chords (armour) and diagonals to the outer
  column's ends; D1's new column also hangs on C1's (background: the gallery's wind).
- rules.py: the level line of fire now starts at the barrel's pivot (RECESSION_Y), as the aim window already did; at
  0.6 of the device's height the 20mm's line ran 33 over its floor and the armour below the barrel counted as blocking.
  No installed plan's result changed.
- Checked: rules 0 errors / 0 warnings, physics STANDS (max stress 0.47, sag 49), cut test 0 falls.

**AI** (`CAI_DoorTrim`, `CAI_Defaults.DoorTrim`, every think step): the segments' nodes by the plan's ids
(`data.OriginalToActual`; `FortDoorTrim` carries them; by position only as a fallback, they move ~30 by the time a
weapon stands); the weapon in the socket is found next to the real
nodes of the cell's front post (on its floor, not on its roof); the window is the elevation it fires at to hit each
living enemy reactor, the shell's low arc for cannon and 20mm (speed 6000, gravity 981; data/weapons, weapon_pack),
the straight line for beams, 3 degrees either side, each ray 6 above and below. Pieces it needs become doors at once;
the others armour, one per step, from 400 metal on. An empty socket keeps what it has. Logs `DOORTRIM_WIN` and
`DOORTRIM`. What it gives (`t_doortrim.lua`, high fort): a level target needs only the three upper doors (all lower
pieces armour); both enemy forts alive or the low one only: lower pieces open (cannon in C1: all but the front post's).

To watch: shots of C1/D1 hitting their own armour or doors' frames (window too narrow); the metal the swaps cost;
whether the new columns hold under fire.

Second match with door columns (14.11.2026): it works. Five swaps (high forts T101 and T102, C1 cannon at 560-565 s:
window -5..10.5 against both low forts' reactors, the outer column's lower piece opened; closed again at 680 / 760 s).
T101's piece closed at 760 s and opened again at 815 s, the window unchanged (its nodes a few px moved): a door now
closes only when a window `CloseMargin` (1) degree wider still misses it.

## Matches

| Date | Plan (game plan) | Result | Notes |
|---|---|---|---|
| 01.11.2026 | ToGHngA1 kept (weapon_pack's plans were not in `Originals`) | AI won, 10.2 min | the player fired little; weapon_pack's three hanging plans added to `Originals` |
| 01.11.2026 | Stalactites-3 forced (ToGW1) | aborted | stuck at plan action 12: the back foundation (-3100, -1350) was created along the rock, CS_OBSTRUCTION (`ensure_node_hanging`) |
| 01.11.2026 | Stalactites-3 forced (ToGA1) | player won, 9.1 min | the rockets never fired (post in their line of fire, `clear_recent_blockers`), 42 smoke shells wasted; the lip foundation refused; the player's two flak and two cannons (4 shots) took the reactor; AI metal < 150 for 61 % of the match |
| 01.11.2026 | Stalactites-3 forced (ToGA1), difficulty 1 | player won, 19.4 min | EMP rockets 22 shots, but the upgraded rockets (from 6.6 min) and the late cannon 0: the cannon's shot hit the armour above its door (`door_sag`), why the rockets did not fire is not in the log (smoke-cover shots now logged: `SMOKETRY`, `FIRETRY`, `FIREHOLD`); 741 minigun shots, 9 MG kills; at 12.0 min the player (flak, laser, firebeams) cut the lower fort off: rockets, cannon, smoke launcher, armoury, upgrade centre, turbines, battery and store fell within 5 frames (`LOST s=0`), 88-126 struts to rebuild after it; the AI never recovered |

| 01.11.2026 | 2v2, difficulty 1: ally T201 Stalactites-4, enemy T102 Stalactites-4, T202 Stalactites-3 (lower spot) | player's side won, 12.1 min | in both Stalactites-4 forts the snipers in the front column below the starting fort (-767, -637) and their AP upgrades were refused with `CS_UNSTABLE` (the game saw the nodes moving, `v=2-3`, strain ~1.0) and given up, and the fourth mine (-2696) too; plans 2 and 4 got their snipers behind the front column at first; moved forward again the same day for the angle on both enemy forts (see Weapons forward) (this time the upgraded rockets fired 22 times under smoke). Side 2 fell when both reactors went (T202's at 11.4 min) |
| 01.11.2026 | 2v2, difficulty 1: ally T201 Stalactites-1 (lower spot), enemy T102 Stalactites-2, T202 Stalactites-1 (lower spot) | player's side won, 13.6 min | every front-column sniper / cannon / 20mm of all three forts `CS_UNSTABLE` and given up (T201 sniper -997 and 20mm; T202 sniper and cannon; T102 sniper, AP sniper, a mine); side 2 ended with 1 laser + 1 20mm and sat on 1200 metal. The mirrored forts' `sag=115-157`, strain 0.27-1.46 were a logging error (MirrorFort swaps a device's node ids but not PosA/PosB; fixed in `CAI_BuildPlanIndex`): SHAPE shows both sides alike (dy median 10, max ~21), so the refusals are real but not from sag. T102 fell at 12.6 min when the player cut the struts round its reactor |
| 02.11.2026 | 2v2, difficulty 1: ally T201 Stalactites-2, enemy T102 Stalactites-4, T202 Stalactites-3 (lower spot) | player's side won, 17.6 min | first match after "metal out of the bodies": no weapon refused (no `CS_UNSTABLE` on weapons), the starting machine guns sold in the first minute, T102 and T201 built their plans to the end; T202 waited 8 minutes (t 525-1020) on the munitions plant (800 metal; its metal never passed ~540 while it rebuilt 16 miniguns), with two mines, turbine2 and a battery behind it -> plan 3's economy moved before the munitions plant. Side 2 1559 shots (1117 minigun) vs 642, metal 590 vs 1467 (11 turbine2 on side 1) |
| 02.11.2026 | 1v1, Stalactites-4 (swarm) forced | aborted at ~6.5 min | both portals and `CONNECT` built; the first launcher was refused before the portals (`CS_INVALIDNODES`) and placed once the struts stood (now after them); both launchers ready from 5.3 / 5.8 min, no missile left in ~1 min: the built-in `LaunchMissile` fires with `FIREFLAG_TERRAINBLOCKS` (rock between the pocket and the target), now replaced in ai.lua (no terrain test, logs `PAINT` / `MISSILE`) |
| 02.11.2026 | 1v1, Stalactites-4 (swarm) forced, again | aborted | the sniper painted (`PAINT painted=1`) but the launch was `FIRE_BLOCKED`; only the entry portal glowed, the exit portal stayed dark (the player: connected portals both glow) -> a second `CONNECT` back from the exit to the entry, and `CONNECT` lines in the log (result, both portals' destinations) |
| 02.11.2026 | 1v1, Stalactites-4 (swarm) forced, third | aborted at ~7.7 min | launchers ready only at 7.0 / 7.2 min, no `PAINT` before the end; no `CONNECT` line at all although the build passed both CONNECT actions (the wrapper's pcall may have swallowed an error). Assumed cause of the dark exit portal: CONNECT runs while the exit strut is still being built -> ai.lua now checks every 5 s that each CONNECT's portal leads to its destination and connects again (`PORTAL` lines), and logs `CONNECT` before anything else |
| 02.11.2026 | 1v1, Stalactites-4 (swarm) forced, fourth | (running) | `PORTAL`/`CONNECT` lines showed the cause: the entry portal 308-304 was connected to 307-308, the back CONNECT failed (dest=0-0). MirrorFort/OffsetFort renumber the plan's nodes (`MakeAINodesInSequence`) but not a CONNECT's destination ids -> replaced in ai.lua (destinations mapped too); checked on plan 4 in Lua (both CONNECTs point at the other portal) |
| 02.11.2026 | 1v1, Stalactites-4 (swarm) forced, fifth (with the renumbering fix) | (running at ~5 min) | **the launchers fired** (`MISSILE ... result=FIRE_SUCCESS`, 36 swarm missiles in the SNAPs by ~5 min). The first CONNECT failed while the exit strut was still being built (`cp=-1`), the portal check connected the back direction (`CP_SUCCESS`), then both plan CONNECTs succeeded (dest = the other portal both ways); the missiles leave the exit portal towards the enemy (the player) |
| 02.11.2026 | (same match, until ~5.5 min) | - | workshop only at 3.9 min (machine gun, sniper, two turbines, four mines before it), first launcher placed 4.3 / built 5.3 min, the second placed 4.9 min, still building; metal mostly under 300 -> plan 4 reordered as a rush (the user): mine, workshop, sniper, portals, first launcher (action 102 instead of 131), then mines, machine gun, turbine, second launcher |
| 02.11.2026 | 1v1, Stalactites-4 swarm rush with hidden launchers, forced | player won, 15.1 min | first launcher placed 3.4 / ready 4.4 min (5.3 before), portals 3.6 / 4.0 min, second launcher ready 7.3 min, warheads 11.5 min; 3 launches `FIRE_SUCCESS`, 1 `FIRE_ENERGY`: energy 80-900 from 5 min on (a swarm volley 1000 energy, a warhead 4000, the portals drain all the time) while metal sat at its cap of 900 from 5.3 to 8.6 min with one turbine; the player's 135 20mm and 288 shrapnel shots took 7 snipers and the reactor -> plan 4: two turbines right after the first launcher (before the portals), four turbines (the gallery's slots) all upgraded to turbine2 before the warheads |
| 02.11.2026 | 1v1, Stalactites-4 (turbines, mine guard, late cannon), forced | player won, 18.2 min | launcher 1 ready 4.0 min, portals 3.9 / 4.0, launcher 2 6.8, upgrade centre 8.4, warheads 10.9 / 11.6, munitions 12.3, cannon 14.8; launches: swarm 9 `FIRE_SUCCESS` (126 missiles), warheads 10 (all shot down: `damagedmissile2`, the player's 108 flak shots), 4 `FIRE_ENERGY`, 1 `FIRE_METAL`, 3 `FIRE_BLOCKED` (before the portals connected); kills flak 6, cannon, turbine, 2 sandbags. The spotter is the weak point: `PAINT` painted=0 in 58 of 87 requests (9 with no sniper at all), snipers lost 9 times to 1236 shrapnel shots |
| 02.11.2026 | 2v2, random: ally T201 Stalactites-4 (lower spot), enemy T102 Stalactites-2, T202 Stalactites-3 (lower spot) | player's side won, 15.6 min | the missile extension of plans 1-3 came too late to matter: T102 (plan 2) reached action 374 of 422 (the extension starts ~390; rebuild queue 47-312 at the end), T202 (plan 3) reached its first launcher at ~13.3 min (action 458, `CS_OCCUPIED`, then waiting) and stayed there to the end. The ally T201 (plan 4) fired 10 swarm volleys and 8 warheads (`FIRE_SUCCESS`), painted in 38 of 91 requests; T202's munitions plant again `UNSTABLE` |
| 13.11.2026 | 2v2 AI vs AI, all four Stalactites-5 forced, all drew guns (log_20261113-220255) | side 1 won, 14.1 min | first test of the Bastion: sniper placed 26-27 s, workshop 82 s, first turbine 165-167 s, strip +89 metal per strut (30-55 s, armour back 640-700 s), buzzsaw 275-290 s (front forts 3 volleys, struts only), munitions placed 415-446 s, cannon in C1 placed 525-547 s / built ~635-660 s, 20mm in B2 558-625 s, D1 only on side 1 (745 / 795 s), upgrade centre 640-669 s with all turbine upgrades right after. No `CS_UNSTABLE` on any heavy weapon. Decided by the first cannon shot: T101's took all four of T102's turbines at 638 s (`cannon>turbine:4`, one shot), T201's T202's at 660 s; side 2 then had no energy (`VOLLEY_HOLD energy=0`, T202 m=0 e=0 at 700 s) and fired cannon 5 / 20mm 16 against 12 / 99. T202's reactor fell to a direct cannon hit at 691 s, T102's at 845 s. Side 1 lost only snipers and buzzsaws. Front-fort snipers mostly blind (hold 333-489, seen 38-42), 25-36 sniper hits on sandbags per fort |
| 13.11.2026 | 2v2 AI vs AI, all four Stalactites-5 forced; T101 drew beams, the others guns (log_20261113-235556) | side 1 won, 12.6 min | first beams fort: factory placed 416 s / built 506 s, laser in C1 placed 545 s / built 665 s, B2's firebeam refused (`result=-8`), refilled with a laser (placed 600 s / built 720 s), firebeam in D1 placed 727 s (not built by the end). The lasers decided it: T101's first laser shot (667 s) and its 2-laser volley (752 s) each went through the enemy's B1 door, killed the sniper and 0.5 s later the reactor behind it on the same row (reactor y -998, B1 -997; no projectile damage on either reactor in DEALT), T202 at 668 s, T102 at 753 s. Guns side: munitions 418-433 s, cannon in C1 520-531 s, 20mm in B2 556-606 s, D1 only T102 (heavy5 at 680 s). The gallery lost 2 of T102's 4 turbines at 701 s (not all at once this time). Buzzsaws: 7 placed, 5 lost within 30-60 s, hits only on struts/sandbags; 3 dropped. Low forts' snipers see (seen 150-180), high forts' mostly blind (seen 20-30, hold 300-350). No `CS_UNSTABLE` on heavy weapons; the first sniper's one `CS_UNSTABLE` retry at action 204 again (placed 26-28 s) |
| 14.11.2026 | 2v2 AI vs AI, all Stalactites-5 forced, first door trim (zigzag); T101 and T202 beams, T201 and T102 guns (log_20261114-190731) | side 2 won, 36.8 min | `shieldB1` built on all four forts when the enemy got a laser (390-443 s) and held: T101's reactor fell 0.3 s after its B1 shield was destroyed. Door trim: the AI found a weapon in its socket once (T101's laser at 990 s; the forts stand ~20 off the plan), but closed the empty sockets' doors from 140 s on at 15-100 metal a swap (T101 down to 15, T201 to 4). Rebuilt the same day (door columns in depth, see Door trim) |
| 14.11.2026 | 2v2 AI vs AI, all Stalactites-5 forced, door columns (2nd door trim); T101, T201, T202 beams, T102 guns (log_20261114-200058) | side 2 won, 20.8 min | The AI now saw the weapons in C1/D1 (530-805 s) but swapped nothing: by then the columns' nodes stood ~30 off their plan positions, beyond the 25 of the search by position, and with the plan's segments against the real barrel every window looked like it needed all six pieces. Fixed the same day: nodes by plan id (`data.OriginalToActual`). No sign of own shots on own armour (the logged rays end on enemy doors). Decided by the gallery again: side 1 lost turbines three at a time (905, 1004, 1045 s), its beams starved (lasers 6 and 5 shots, firebeams 2 and 15, against T102's cannon 24 / 20mm 117); reactors 1142 s (T101) and 1248 s (T201). `shieldB1` on all four forts at 556-604 s |
| 14.11.2026 | 2v2 AI vs AI, all Stalactites-5 forced, gallery with sandbags between the turbines; all four guns (log_20261114-205354) | aborted by the user at ~24 min | T101's reactor 650 s, T202's 794 s; then the low T201 and the high T102 could not kill each other for ten minutes (reactors 1.00 / 0.91, both with energy). Cause: the door columns' armour top chord in front of C1 and D1 cut the aim up to 12-14 degrees (rules.aim_window), the low fort needs ~15.5 (T201's window 17..23): its C1/D1 shells hit its own fort. Fixed: the chord is background bracing (aim up 25-31), run_tests checks 18. Door trim still swapped nothing: MakeAINodesInSequence renumbers the plan's node ids in every moved fort and FortDoorTrim kept the old ones (fixed: renumbered with them; the log line now shows the pieces' materials). Gallery: T102 lost turbines in pairs, each time front sandbag + turbine + middle sandbag + turbine in one frame (810 > 700: the sandbags were worn by sniper hits, 19-33 per fort) |
| 14.11.2026 | 2v2 AI vs AI, all Stalactites-5 forced, door columns with background top chord, door-trim ids renumbered (log_20261114-224035) | side 2 won, 26.0 min, no reactor lost | Door trim swapped for the first time (5 swaps, C1 of both high forts, 15-54 metal each; one piece flapped, see Door trim). T101 lost its C1 cannon at 854 s; the blast took the 20mm, a turbine and the gallery's shield post; T101 then sat at 30-470 metal (energy full) and never rebuilt a heavy weapon. At 1210 s T202's laser and firebeam volley went through T101's gallery post (rebuilt as bracing, not yet a shield again) into all three turbines; reactors T101 1276 s, T201 1562 s. Fixed: `CAI_KeepShields`, door trim `CloseMargin` |
| 15.11.2026 | 1v1, the user against Stalactites-5 (T102, beams drawn) (log_20261115-105024) | the user won, 7.1 min | The AI had only its sniper, a buzzsaw and one turbine; no heavy weapon (metal 30-490). The user's second cannon (395 s) fired once at 425 s: through B1's door, the sniper and the reactor in one frame. Fixed: two stacked sandbags between B1 and the reactor |
| 15.11.2026 | AI 2v2, all four Stalactites-5 (log_20261115-132755) | side 2 won, 18.6 min | Mines 88-117 s, stores 263-273 s, plants 363-374 s (the new order works); first heavy weapons only 615-623 s (heavy1's Afford while the plan spent the metal). T202's first heavy cannon shot killed T201's reactor through the sniper and the lower sandbag. Fixed: HeavyHold, third sandbag on 154-155 |
| 15.11.2026 | AI 2v2, all four Stalactites-5 (log_20261115-141235) | side 1 won, 14.5 min, no reactor lost | HeavyHold worked (heavy weapons placed 428-456 s, built 536-566 s). Side 2 lost both reactors along B1: shieldB1 failed because the floor sandbag behind B1 recessed strut 151-155; shelf and third sandbag CS_UNSTABLE. Sandbags behind B1 removed |
| 15.11.2026 | AI 2v2, all four Stalactites-5, sniper nest in the pocket mouth, B1 metal and wood (log_20261115-154610, 2nd match) | side 2 won, 31.5 min | No shot through B1 into a reactor; T101's reactor 857 s (20mm), T201's 1892 s. From ~720 s side 1's sniper rebuild was refused (CS_UNSTABLE, mouth node 133 sank 11) and given up; side 2 rebuilt theirs. Fixed: second diagonal 131-133 |

**Weapons forward, two doors each** (user, 01.11.2026): behind a 135-wide lane the muzzle was ~125 behind the door and
the opening covered too narrow a cone for both enemy forts on 2v2, and a lane had one door only (AP sniper). Every weapon
now stands in the front column (x -2503..-2368, LinkT 0.2, its barrel at the front post's door) with two doors:
- plans 1, 2, 4: the generator's outer layer at x -2318. With full doors in stacked rows (`door_sag`) the generator's
  tie of the outer doors re-created the next row's outer door as armour; `keep_outer_doors` drops such armour copies
  and makes outer-column armour in front of a lane (the starting machine gun's row) a door. `door_span` in hanging forts
  also leaves no armour piece under 45 above or below a door (Stalactites-1's 20mm: 37.5 pieces squeezed to 34-35).
- plan 3: the perch's front door continued down as an outer door wall at x -2260 to the cannon's floor
  (`_s_door_wall`, tied to the front post at each floor, background diagonals; built with each weapon's cell), since
  the generator's layer at x -2318 would start on the perch floor.
- Risk: in the 2v2 match the snipers in this column (plan 4, rows -767 / -637) were refused with `CS_UNSTABLE` (the game
  saw the nodes moving, `v=2-3`). Not explained; if it happens again, run the `Probe` (debugging.md) on the front column.

Checked: rules 0 errors, physics all STANDS (0.33-0.55, sag 32-49), cut test 0 falls, no new background bracing in a
line of fire.

## Open

- No mortars: the ceiling caps their arcs (untested); the game's own hanging plans have none either. Whether the smoke
  launcher's shells clear the ceiling is untested as well.
- The deep plans hang ~1130 below the underside: watch the front post x -2368 and the starting fort's front post 140-158
  under fire.
- The fourth mine site (-2696) stands between the starting fort's pocket posts: built in Stalactites-3's 1v1 match,
  given up in both Stalactites-4 forts of the 2v2 match (no build error logged). Watch it; drop it from `mines` if it
  keeps failing.
- The cut test assumes the player cuts the foreground struts of one storey only, and treats background bracing as
  unbreakable by fire (true for shots; splash and fire damage are not modelled). Watch the next match's `UNLINK`
  records for background bracing lost before the foreground struts around it.
- The AI targets devices only. Cutting the enemy fort's anchor struts under the stalactite would drop the whole fort;
  a map-specific target for struts is not built.
