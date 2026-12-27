#!/usr/bin/env python3
"""FORT 9000 - plans for the hanging forts of Stalactites (1v1 and 2v2), on top of gen_fort.py.

The forts of Stalactites hang from the underside of a stalactite (the game's shared starting fort and plans
ai/forts/hanging/long, TemplateHang-1 recorded on Stalactites 1v1; .dev/docs/maps/stalactites.md). This module adds
the map and its variants to gen_fort (MAPS["Stalactites"], STALACTITES_VARIANTS) and runs gen_fort's own main(), so the
generator file stays the same for the other maps. Hanging changes little for the grid generator: cells are built top
down from the starting fort (no require_support: that rule knows support from below only), every new node is created
from a built neighbour, and foundations on the underside are snapped like ground foundations.

    py gen_hang.py --out <dir>                      # writes fort-t1f1-Stalactites-1..5.lua (5: Bastion)
    py gen_hang.py physics <plans...>               # physics.py check with the map registered

Plan frame (team 1, enemy to the right, y down): the stalactite x -3150..-2500, its underside at y -1350 (the
starting fort's foundations x -3000..-2500); the mine pocket above it, floor y -1500, open to the front; the reactor
centred on its strut at (-2799, -998), box x -2844..-2754, y -1083..-913. Fort 2 of the 2v2 map is the same starting
fort 1600 back and 1200 lower (FortPos (-4100, -150)): both spots' terrain is laid over the plan frame (fwe_frame).
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_fort  # noqa: E402
import rules  # noqa: E402
from gen_fort import _box, _union  # noqa: E402

# Rows: the pocket mouth (-1500), the underside (-1350), the starting fort's storeys (-1198, -1098, -997, -897; -1200
# on the grid: the back posts up to the underside foundations are then 150, StandardMaxLength), two
# 130-high weapon storeys below it and the turbine gallery at the bottom (-637..-507, 130 high: a turbine's box is 127,
# two stacked sandbags 2 x 51). Columns: from row -997 up the starting fort's posts (-2803, -2703, -2603: its rows
# -1198 and -997); below, its bottom nodes (-2753, -2653, -2503) and a 75-wide pair behind the reactor's bottom left
# corner (x -2844 at y -913, 16 above the row -897). The front column is 135 wide (a 150-high cell's diagonal
# within MAX_LINK): in a 100-wide one a sniper's body (70 to each side of a centre 40 ahead of its LinkT point) filled
# the cell and its door could not be cut short and doubled (split_doors found no brace clear of it); its top right
# corner is the starting fort's node 132 (-2401, -1348). The last two columns (-2268, -2168) are outside the shape: the
# generator looks one cell past the front.
_S_ROWS = [-1500, -1350, -1200, -1098, -997, -897, -767, -637, -507]
_S_COLS_UPPER = [-3100, -3000, -2900, -2803, -2703, -2603, -2503, -2368, -2268, -2168]
_S_COLS = [-3100, -3000, -2925, -2850, -2753, -2653, -2503, -2368, -2268, -2168]

# the shape: the back block (tech and eco, against the stalactite's back half), the front column (weapons, in front
# of the starting fort's front post, x -2503), and the bottom (two weapon storeys and the turbine gallery)
_S_BACK = _box(-3100, -2900, -1350, -637)
_S_FRONT = _box(-2503, -2368, -1350, -507)
_S_BOTTOM = _box(-3100, -2368, -897, -507)
_S_SHAPE = _union(_S_BACK, _S_FRONT, _S_BOTTOM)

# The turbine gallery: turbines on its floor (-507) at LinkT 0.5, background bracing all round (the wind passes, the
# player sees nothing), its front cell split at half height for two stacked sandbags. Below it there is nothing (the
# abyss), to its left open air for ~800 (the back wall reaches x -3891 at y -552), to its right the enemy.
_S_GALLERY = dict(turbine_floor_y=-507, turbine_floor_t=0.5, turbine_roof_max_y=-10000, turbine_min_w=95,
                  turbine_row_open=True, hidden_box=[(-3100, -2368, -637, -507)],
                  split_cell=[(-2503, -637)], sandbag_slots=[(0, "floor", 0.5), (0, "mid", 0.5)])

# The hub (like Vanilla's, before the first plan step): a node inside the starting fort's two front storeys, background
# spokes up to the underside foundations 131 and 142 and to the front post's nodes around it. The front column hangs on
# the starting fort's front post 131-140-158-161-162; its weakest piece 140-158 was the peak of every plan (physics.py
# 0.46-0.71), with the hub the load goes up to the rock directly (rockets 0.71 -> 0.60, miniguns 0.46 -> 0.33).
# Background bracing: the starting machine gun fires through the lane below.
_S_HUB_NODE = (-2545, -1175)
_S_HUB = [((-2501.92, -1198.62), _S_HUB_NODE, "backbracing")] + [
    (_S_HUB_NODE, q, "backbracing") for q in ((-2500.0, -1350.0), (-2600.0, -1350.0), (-2602.0, -1198.5),
                                              (-2503.24, -1096.45), (-2502.82, -996.69), (-2602.7, -996.8),
                                              (-2652.3, -1097.6))]

# The shield of the storey under the mines (the anchor row: a player cuts the fort off the rock there) and of the mine
# pocket, early in every plan (after the first mine). Nothing fires in these rows (the top front cell is armour, the
# first weapon row is -1098), so the wood can be solid:
# - the pocket mouth (x -2500, y -1650..-1500, the only opening to the mines) armour: the starting fort's post 134-135
#   and a new foundation on the pocket's roof edge (-2500, -1650);
# - the starting fort's front post 133-132 (x -2400, below the pocket floor) armour;
# - two wood layers in front (x -2320, -2280) from y -1590 (in front of the pocket mouth) down to y -1200,
#   triangulated; the first is braced back to the pocket wall's foundation (-2500, -1650). The rock lip over the mouth
#   takes no foundations (its edges are "rocks01", only "foundations" edges do): the lip foundation (-2320, -1686) of
#   the first version was refused with CS_OBSTRUCTION (Stalactites-3 match, 01.11.2026).
_S_SHIELD = ("struts", [
    ((-2500.0, -1500.0), (-2499.33, -1599.47), "armour"),
    ((-2499.33, -1599.47), (-2500, -1650), "armour"),
    ((-2400.17, -1498.31), (-2400.8, -1348.2), "armour"),
    ((-2400.17, -1498.31), (-2320, -1500), "bracing"),
    ((-2400.8, -1348.2), (-2320, -1350), "bracing"),
    ((-2320, -1500), (-2320, -1350), "bracing"),
    ((-2320, -1500), (-2320, -1590), "bracing"),
    ((-2320, -1590), (-2500, -1650), "bracing"),
    ((-2320, -1590), (-2400.17, -1498.31), "bracing"),
    ((-2320, -1500), (-2400.8, -1348.2), "bracing"),
    ((-2368, -1200), (-2320, -1200), "bracing"),
    ((-2320, -1350), (-2320, -1200), "bracing"),
    ((-2400.8, -1348.2), (-2320, -1200), "bracing"),
    ((-2320, -1500), (-2280, -1500), "bracing"),
    ((-2320, -1350), (-2280, -1350), "bracing"),
    ((-2320, -1200), (-2280, -1200), "bracing"),
    ((-2280, -1500), (-2280, -1350), "bracing"),
    ((-2280, -1350), (-2280, -1200), "bracing"),
    ((-2320, -1500), (-2280, -1350), "bracing"),
    ((-2320, -1350), (-2280, -1200), "bracing"),
])


def _shielded(plan, shield=None):
    """The plan with _S_SHIELD (or the variant's own "shield") right after its first step that builds a mine (the top
    front cell first: the lowest layer struts start at its front node (-2368, -1200))."""
    k = _first_mine(plan)
    return plan[:k + 1] + [("build", [(-2503, -1200)]), shield or _S_SHIELD] + plan[k + 1:]


def _first_mine(plan):
    return next(i for i, (step, items) in enumerate(plan) if step == "eco" and "mine" in items)


def _shift_modules(v):
    """Module "after" counts plan steps: the sale put in front of the plan and the shield's two steps after its first
    mine move the steps they follow."""
    k = _first_mine(v["plan"]) + 1
    v["modules"] = [dict(m, after=m["after"] + (1 if m["after"] < k else 3)) if isinstance(m["after"], int) else m
                    for m in v.get("modules", [])]


# The deep fort (plans with four heavy or tall front weapons: 20mm cannons, cannons and rockets need a storey of 125+,
# their boxes are 111-121 high): below the starting fort four 135-high storeys and the gallery (-357..-222). 135, not
# 130: a cannon's door cut to its shot (92.5) left an armour piece of exactly 37.5 (StandardMinLength) in a 130-high
# storey, and the ties between stacked outer doors were as short; both were refused in physics.py once the fort sagged.
# The munitions plant and the armoury (170 high) stand on a back-block floor and reach through the storey above
# (clear_boxes: the struts they cross become background bracing).
_S_DEEP_ROWS = _S_ROWS[:6] + [-762, -627, -492, -357, -222]
_S_DEEP_SHAPE = _union(_box(-3100, -2900, -1350, -492), _box(-2503, -2368, -1350, -222), _box(-3100, -2368, -897, -222))
_S_DEEP = dict(rows=_S_DEEP_ROWS, turbine_floor_y=-222, hidden_box=[(-3100, -2368, -357, -222)],
               split_cell=[(-2503, -357)],
               crossbrace_keep=[(-2503, -2368, -1350, -357), (-3100, -2368, -897, -357)],
               large_t=0.2)
# The gallery's narrow cells behind the reactor (75 wide, no turbine fits) right after the first turbine: left to the
# final pass, the bottom had sheared by then and their 75-long struts were 25-33 long (physics.py, refused)
_S_GALLERY_NARROW = ("build", [(-3000, -222), (-2925, -222)])
# Heavy weapons and rockets stand in the cell behind the front column (x -2653..-2503, 150 wide) and fire through the
# front cell, their lane (door in front, background diagonals): in the front cell itself a cannon's body (95 to each
# side of a centre 18 ahead of its LinkT point) filled the 135-wide cell, and split_doors found no brace clear of it,
# so the door stayed one full door (the AP sniper shoots through one)
# The smoke launcher (lobbed, assumed 127 high) needs open air above it: in a hanging fort only in front of the front
# column. A perch hung from the front column's nodes at x -2368 in the storey -897..-762 (130 high): wooden floor, a
# door roof and a door in front, a background diagonal, and a background hanger up to (-2368, -997) (the starting machine
# gun fires through it at ~-937). The front cell behind it holds no weapon (the perch stands in its line of fire). Its
# front x -2260 is off the grid (the grid's spare column -2268 would be a node the struts step does not create).
_S_PERCH = ("struts", [((-2368, -897), (-2260, -897), "door"), ((-2368, -762), (-2260, -762), "bracing"),
                       ((-2260, -897), (-2260, -762), "door"), ((-2368, -897), (-2260, -762), "backbracing"),
                       ((-2368, -997), (-2260, -897), "backbracing")])
# The weapons below the perch get their second door from it: the perch's front door continued down as an outer door wall
# x -2260 (108 in front of the front post) to the cannon's floor, tied back to the front post at every floor, braced
# with background bracing like the generator's layers (its own outer layer at x -2318 would start on the perch's floor
# and on these ties). door_layer_skip keeps the generator from hanging a third layer on it.
def _s_door_wall(top, floors):
    out = []
    for y in floors:
        out += [((-2260, top), (-2260, y), "door"), ((-2368, y), (-2260, y), "armour"),
                ((-2368, top), (-2260, y), "backbracing")]
        top = y
    return ("struts", out)

MAP = {
    "plan_dir": "ai/forts/hanging/long",
    "base_plan": "fort-t1f1-TemplateHang-1.lua",
    "fwe": "Stalactites.fwe",
    "solid_minus1": True,          # the cave ceiling and the back walls are block -1
    # both 2v2 spots in the plan frame (fort 1 is also the 1v1 fort): x' = -2500 + (x - anchor x), y' = -1350 + ...
    "fwe_frame": {"plan_anchor": (-2500, -1350), "anchors": [((-2500, -1350), False), ((-4100, -150), False)]},
    "cols": _S_COLS,
    "upper_y": -997,
    "cols_upper": _S_COLS_UPPER,
    "rows": _S_ROWS,
    "reactor": (-2799, -998),
    # the starting fort's body (the reactor and the struts around it): no cells; its front post x -2503 is the back
    # wall of the front column
    "keepout": [(-2900, -2510, -1350, -897),
                # in front of the pocket mouth (the starting fort's nodes 133/132 would make it a connecting cell)
                (-2400, -2200, -1500, -1350)],
    "snap": 45,
    "ground_snap": 25,
    "rock_clear": 15,
    # the underside foundations are created from the node below them (straight up, at most 150), never along the rock
    "found_from_below": True,
    # cells hang from the cells above them (filter_supported_hanging), built after them
    "require_support": True,
    "hanging": True,
    # the plans' devices stand where the generator puts them (no proven slots of the game's plan fit this shape: its
    # workshop and factory stand around the reactor)
    "tech_slots": {
        # the back block's floors, the device at the right end of the back cell (its box x -3095..-2915 over the
        # post x -3000, which turns to background bracing; tech_spill)
        "workshop": [((-3100, -1200), (-3000, -1200), 0.95)],
        "upgrade": [((-3100, -997), (-3000, -997), 0.95)],
        "factory": [((-3100, -767), (-3000, -767), 0.95)],
    },
    "tech_spill": True,
    "prereq": {"cannon": "munitions", "cannon20mm": "munitions", "munitions": "workshop"},
    # batteries and stores high in the back block first, so its column is built down from the underside: on the lowest
    # free floors (the generator's default) the back column was built up from the gallery, and the struts closing it
    # to the underside were 240-277 long when the fort had sagged (physics.py, refused)
    "use_eco_slots": True,
    "eco_slots": [((-3100, -1098), (-3000, -1098), 0.5), ((-3000, -1098), (-2900, -1098), 0.5),
                  ((-3100, -897), (-3000, -897), 0.5), ((-3000, -897), (-2925, -897), 0.5)],
    "eco_orig": False,
    # the mine pocket's floor (TemplateHang-1's three sites; TemplateHang-2 puts a fourth at -2695.75, between the
    # starting fort's pocket posts, last in every plan)
    "mines": [
        {"ground": (-2823.35, -1500.0)},
        {"ground": (-2950.95, -1500.0)},
        {"ground": (-3078.55, -1500.0)},
        {"ground": (-2695.75, -1500.0)},
        # a fifth site in front of it (plan 4, under the swarm launchers' portal; the player's mine of 02.11.2026)
        {"ground": (-2568.15, -1500.0)},
    ],
    "rebrace_after_mine": [],
    # the starting fort's machine gun stands on its bottom strut 162-157 (y -897) and fires through its door 161-162 at
    # x -2503: the front cell ahead of it is a fire lane (door in front, background diagonals)
    "lane_cells": [(-2503, -897)],
    # the starting machine gun (strut 157-162), sold by every plan's first step
    "orig_devices": [((-2653.35, -896.52), (-2503.34, -896.14), "machinegun")],
    "clear_fire_lines": True,
    "split_doors": True,
    # the front post sags against the weapon behind it: the doors reach door_sag higher than the shot needs
    "door_sag": 25,
    # both diagonals of every cell background bracing (background_skeleton), not through the reactor or the starting
    # machine gun's cell (strut 162-157, y -897, firing through door 161-162 at x -2503)
    "skeleton": True,
    "skeleton_keepout": [(-2844, -2754, -1083, -913), (-2610, -2503, -997, -897)],
    # the starting fort's storeys (the neck every hanging load passes) and the storey above the deep fort
    "skeleton_levels": {-1275: 8, -1150: 8, -1047: 8, -947: 8},
    "door_layers": 2,
    "light_roof": True,
    "weapon_min_w": 95,
    "weapon_pick_best": True,
    "single_diagonal": True,
    # the front column and the two weapon storeys crossbraced (what the enemy shoots at, heavy weapons)
    "crossbrace_keep": [(-2503, -2368, -1350, -637), (-3100, -2368, -897, -637)],
    "aa_y": -1050,
    "spr_map": "Stalactites",
    "header": "FortTeam = 1; FortId = 1; FortPos = { x = -2500.000000, y = -1350.000000 }; ",
    "variants": "STALACTITES_VARIANTS",
    "footing": _S_HUB,
}
MAP.update(_S_GALLERY)

# Front cells (left x -2503) by floor: -1200 (150 high, its front from the starting fort's node 132 slanted: no short
# door fits) stays armour and shields the anchor row on the underside; -1098 and -997 (100 high: a weapon there keeps a
# full door, split_doors finds no brace clear of a sniper's box) take machine guns, or the first sniper; -897 is the
# starting fort's machine gun's fire lane; -767 and -637 (130 high) take the snipers and the laser behind two short
# doors in a row (door_layers) against the AP sniper.
# Swarm missiles out of the mine pocket (plan 4, the player's layout of 02.11.2026): the inverted launchers hang from the
# pocket's roof (y -1650, flat from x -3100 to the mouth at -2500) over the two right mine sites (the mines below them
# stay: five mine sites) and fire straight down into the entry portal 72 below the roof, held by background bracing
# only (the missiles pass it) from the starting fort's mouth post 134-135 and one foundation on the roof between the
# launchers (only x -2700..-2500 of the roof takes foundations; created straight up from a node below it, like every
# Stalactites foundation). The exit portal stands upright in front of the shield's outer wood layer (x -2280), with nothing in front
# of it. Orientation: a portal maps its strut A->B onto the destination's A->B and keeps the crossing side, so a
# missile falling through A(west)->B(east) leaves A(lower)->B(upper) to the right (towards the enemy; mirrored forts
# mirror both portals); confirmed in the test match of 02.11.2026 (the missiles flew to the enemy).
_S_SWARM_SITES = [(-2696.12, -1650.0), (-2568.52, -1650.0)]
# The launchers' cover, before the first launcher (the user, 02.11.2026: the player must not see what is built there;
# the portals are the surprise, from then on he knows missiles come). A launcher hangs 90 from the roof and is 64 wide
# (missileswarm.lua), the game hides a device only in front of closed triangles: background triangles from the mouth
# post 134-135 and the roof foundation (-2632, -1650) over x -2745..-2500 down to the portal's row (-1578), whose nodes
# they are. Left open: a strip ~20 high along the roof west of x -2700 (the roof there takes no foundations) and below
# the lines from (-2632, -1600) to the portal's ends until the portal closes them.
_S_SWARM_COVER = ("struts", [
    ((-2499.33, -1599.47), (-2555, -1578), "backbracing"),
    ((-2500, -1650), (-2555, -1578), "backbracing"),
    ((-2500, -1500), (-2555, -1578), "backbracing"),
    ((-2555, -1578), (-2632, -1600), "backbracing"),
    ((-2632, -1600), (-2632, -1650), "backbracing"),
    ((-2555, -1578), (-2632, -1650), "backbracing"),
    ((-2632, -1600), (-2705, -1578), "backbracing"),
    ((-2632, -1650), (-2705, -1578), "backbracing"),
    ((-2705, -1578), (-2745, -1625), "backbracing"),
    ((-2632, -1650), (-2745, -1625), "backbracing"),
])
# the entry portal on the cover's bottom nodes
_S_PORTAL_IN = ("struts", [((-2705, -1578), (-2555, -1578), "portal")])
_S_PORTAL_OUT = ("struts", [
    ((-2280, -1500), (-2210, -1500), "bracing"),
    ((-2320, -1590), (-2210, -1500), "backbracing"),
    ((-2320, -1590), (-2210, -1630), "bracing"),
    ((-2280, -1500), (-2210, -1630), "backbracing"),
    ((-2210, -1500), (-2210, -1630), "portal"),
])
_S_PORTAL_LINK = ((-2705, -1578), (-2555, -1578), (-2210, -1500), (-2210, -1630))
# and back (exit -> entry, the same ends paired); a CONNECT fails while a portal strut is still being built (test match
# 02.11.2026: the back one succeeded first; ai.lua checks and reconnects every 5 s)
_S_PORTAL_BACK = _S_PORTAL_LINK[2:] + _S_PORTAL_LINK[:2]

# The mines behind the portal (the user, 02.11.2026: not at the start, but well protected once the enemy has its later
# weapons): two sandbags on the floor right in front of the pocket mouth (the starting fort's struts 134-133 and
# 133-(-2320, -1500), 100 and 80 long; their boxes recess the shield's wood diagonal there) and the shield's inner post
# over the mouth (-2320, -1590..-1500) armour; the mouth itself is armour since the shield
_S_MINE_GUARD = [
    ("device", [("sandbags", (-2500, -1500), (-2400.17, -1498.31), 0.5),
                ("sandbags", (-2400.17, -1498.31), (-2320, -1500), 0.5)]),
    ("struts", [((-2320, -1590), (-2320, -1500), "armour")]),
]
# Plans 1-3 end with the swarm launchers (the user, 02.11.2026: an extension once everything else stands; the roof over
# the mines is free there, the exit portal fits in front): a plain sniper as spotter (their snipers become AP snipers,
# which cannot spot), the cover, the hidden launcher, the portals, the mine guard, the second launcher, warheads
_S_SWARM_LATE = [
    # the spotter in the starting machine gun's fire lane (front cell -997..-897, free since every plan sells that gun);
    # left to the generator it took the slanted top front cell, whose armour door reached into its body
    ("build", [(-2503, -897, "sniper")]),
    ("weapons", ["sniper"]),
    _S_SWARM_COVER,
    ("ground", [("missileinv", _S_SWARM_SITES[0])]),
    ("eco", ["battery"]),
    _S_PORTAL_IN,
    _S_PORTAL_OUT,
    ("connect", [_S_PORTAL_LINK, _S_PORTAL_BACK]),
] + _S_MINE_GUARD + [
    ("ground", [("missileinv", _S_SWARM_SITES[1])]),
    ("upgrades", ["missile2inv", "missile2inv"]),
]

STALACTITES_VARIANTS = {
    # 1, cannons: an early sniper, then the workshop and the munitions plant (on the back block's floor -627, through
    # the storey above), two 20mm cannons (-627, -357) and two cannons (-762, -492) one above the other behind the deep
    # fort's four 135-high front cells, each its own row, firing through its lane and short doors
    "cannons": {
        "title": "Early sniper, then two 20mm cannons and two cannons in the front column, deep fort (Stalactites)",
        "shape": _S_DEEP_SHAPE,
        "tech_slots": {"munitions": [((-3100, -627), (-3000, -627), 0.5)]},
        # the second door layer on every other row (cannons): on all four the outer doors hanging off the front post
        # x -2368 took its armour to 0.78 in physics.py, on two 0.64
        "cfg": dict(_S_DEEP, clear_boxes=["munitions"],
                    large_cells=[(-2503, -627, 0.2), (-2503, -762, 0.2), (-2503, -357, 0.2), (-2503, -492, 0.2)],
                    weapon_cells=[(-2503, -997, "sniper", 0.2), (-2503, -1098, "machinegun", 0.5)]),
        "plan": [
            ("weapons", ["sniper"]),
            ("tech", ["workshop"]),
            ("eco", ["mine"]),
            ("tech", ["munitions"]),
            # a 20mm costs 600 metal / 4000 energy, a cannon more: a store and a battery before the first
            ("eco", ["mine", "store", "battery"]),
            ("weapons", ["cannon20mm"]),
            ("eco", ["turbine"]),
            _S_GALLERY_NARROW,
            ("weapons", ["cannon"]),
            ("defence", ["sandbags", "sandbags"]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine", "mine"]),
            ("weapons", ["cannon20mm"]),
            ("tech", ["upgrade"]),
            ("eco", ["battery"]),
            ("upgrades", ["sniper2"]),
            ("eco", ["turbine"]),
            ("weapons", ["cannon"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("upgrades", ["minigun"]),
            ("eco", ["mine", "turbine"]),
            ("upgrades", ["mine2", "mine2"]),
        ] + _S_SWARM_LATE,
    },
    # 2, laser: workshop -> factory -> laser behind the 130-high front cell below the starting fort, a sniper below it
    "laser": {
        "title": "Laser below the starting fort, a sniper below it and a minigun above, turbines in the bottom gallery (Stalactites)",
        "shape": _S_SHAPE,
        # laser and sniper behind the front column (x -2653..-2503), firing through its empty cells (lanes): in the front
        # column below the starting fort plan 4's snipers were refused with CS_UNSTABLE (see miniguns)
        "cfg": {"large_cells": [(-2503, -767, 0.2)],
                "weapon_cells": [(-2503, -637, "sniper", 0.2), (-2503, -1098, "machinegun", 0.5)]},
        "plan": [
            ("tech", ["workshop"]),
            ("eco", ["mine"]),
            ("tech", ["factory"]),
            ("weapons", ["sniper"]),
            ("eco", ["turbine", "mine", "store", "battery"]),
            ("weapons", ["laser"]),
            ("eco", ["turbine"]),
            ("defence", ["sandbags", "sandbags"]),
            ("aa", ["machinegun"]),
            ("eco", ["mine", "turbine"]),
            ("tech", ["upgrade"]),
            ("eco", ["battery"]),
            ("upgrades", ["sniper2"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("upgrades", ["minigun"]),
            ("eco", ["turbine", "mine"]),
            ("upgrades", ["mine2"]),
        ] + _S_SWARM_LATE,
    },
    # 3, rockets: the armoury first, two EMP rockets (-> rockets) behind the front cells -627 and -492, the smoke launcher on
    # the perch in front of the empty cell -762, two machine guns (-> miniguns) in the 100-high cells; late the
    # munitions plant (the armoury opens it, PrerequisiteAlt) and a cannon behind the lowest front cell (-357)
    "rockets": {
        "title": "Rocket rush with smoke: two EMP rockets -> rockets, smoke launcher perch, two miniguns, late cannon, deep fort (Stalactites)",
        "shape": _S_DEEP_SHAPE,
        "tech_slots": {"armoury": [((-3100, -627), (-3000, -627), 0.5)],
                       "munitions": [((-3000, -492), (-2925, -492), 0.6)]},
        # the second door layer for the first rocket and the cannon (every other row, see cannons)
        "cfg": dict(_S_DEEP, clear_boxes=["armoury", "munitions"],
                    door_layer_skip=[(-2260, -627), (-2260, -492), (-2260, -357)],
                    prereq={"cannon": "munitions", "cannon20mm": "munitions", "munitions": "armoury"},
                    large_cells=[(-2503, -357, 0.2)],
                    weapon_cells=[(-2503, -627, "rocketemp", 0.2), (-2503, -492, "rocketemp", 0.2),
                                  (-2503, -1098, "machinegun", 0.5), (-2503, -997, "machinegun", 0.5)],
                    lane_cells=[(-2503, -897)],
                    weapon_struts=[((-2368, -762), (-2260, -762), 0.5, "smokebomb")]),
        "plan": [
            ("tech", ["armoury"]),
            ("eco", ["mine"]),
            ("aa", ["machinegun"]),
            # the perch hangs on the front cell -897..-762 (built first, with the lane cell above it); its door continued
            # down is the upper rocket's second door, so it comes before the rocket
            ("build", [(-2503, -762), (-2503, -627)]),
            _S_PERCH,
            _s_door_wall(-762, [-627]),
            ("weapons", ["rocketemp"]),
            ("eco", ["turbine", "mine"]),
            _S_GALLERY_NARROW,
            ("build", [(-2503, -492)]),
            _s_door_wall(-627, [-492]),
            ("weapons", ["rocketemp"]),
            ("weapons", ["smokebomb"]),
            ("tech", ["upgrade"]),
            ("eco", ["turbine", "battery"]),
            ("upgrades", ["rocket", "rocket"]),
            ("defence", ["sandbags", "sandbags"]),
            ("aa", ["machinegun"]),
            ("upgrades", ["minigun", "minigun"]),
            ("eco", ["mine", "store", "turbine"]),
            # the economy before the munitions plant (800 metal): in the 2v2 match of 02.11.2026 the fort never had more
            # than ~540 metal while it rebuilt its miniguns, and waited 8 minutes on the plant with the mines behind it
            ("upgrades", ["turbine2", "turbine2"]),
            ("eco", ["battery", "mine"]),
            ("upgrades", ["mine2", "mine2"]),
            ("tech", ["munitions"]),
            ("build", [(-2503, -357)]),
            _s_door_wall(-492, [-357]),
            ("weapons", ["cannon"]),
        ] + _S_SWARM_LATE,
    },
    # 4, swarm missiles (the player's layout, Stalactites 2v2 of 02.11.2026): two inverted swarm launchers hang from the
    # mine pocket's roof over the two right mine sites and fire down into a portal below them (y -1578, the pocket is
    # 150 high), its partner stands upright in front of the shield and sends them out towards the enemy; a plain sniper
    # paints the target (an AP sniper cannot spot: SpotterFactor 0), both launchers become warheads late
    "swarm": {
        "title": "Swarm missile rush: workshop, spotter sniper, hidden launcher, portals; warheads, late cannon below (Stalactites)",
        # the snipers behind the front column like plan 2's sniper (in the front column itself both were refused with
        # CS_UNSTABLE in the 2v2 match of 01.11.2026)
        "shape": _union(_S_SHAPE, _box(-2653, -2368, -507, -372)),
        "tech_slots": {"munitions": [((-3000, -637), (-2925, -637), 0.6)]},
        "cfg": {"weapon_cells": [(-2503, -1098, "machinegun", 0.5), (-2503, -997, "machinegun", 0.5),
                                 (-2503, -767, "sniper", 0.2), (-2503, -637, "sniper", 0.2)],
                "rows": _S_ROWS + [-372], "clear_boxes": ["munitions"], "large_cells": [(-2503, -372, 0.2)]},
        # a rush (the user, 02.11.2026): the first test built the workshop at 3.9 min and the first launcher at 5.3 min
        # (machine gun, sniper, two turbines and four mines before it), the second was still building at the end.
        # Now one mine (the shield follows it), the workshop, the spotter sniper while it builds (a plain one: an AP
        # sniper cannot spot), the portals, the first launcher; the starting reactor's energy pays for it (2500)
        "plan": [
            ("eco", ["mine"]),
            ("tech", ["workshop"]),
            ("weapons", ["sniper"]),
            # the cover first (it also holds the roof foundation: a launcher placed with no node of ours nearby was
            # refused with CS_INVALIDNODES, test match 02.11.2026), then the hidden launcher, then the portals
            _S_SWARM_COVER,
            ("ground", [("missileinv", _S_SWARM_SITES[0])]),
            # energy before the portals: a swarm volley costs 1000 energy, a warhead 4000, the portals drain energy all
            # the time. In the rush test (02.11.2026) the first launcher was ready at 4.4 min, but energy fell to
            # 80-900 from 5 min on (one launch FIRE_ENERGY) while metal sat at its cap of 900 from 5.3 to 8.6 min with
            # one turbine: turbines (200 metal, 800 energy) turn that metal into energy
            ("eco", ["turbine", "turbine"]),
            _S_PORTAL_IN,
            _S_PORTAL_OUT,
            ("connect", [_S_PORTAL_LINK, _S_PORTAL_BACK]),
            ("eco", ["mine"]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine", "battery"]),
            ("ground", [("missileinv", _S_SWARM_SITES[1])]),
            ("eco", ["turbine", "mine"]),
            ("tech", ["upgrade"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("aa", ["machinegun"]),
            ("defence", ["sandbags", "sandbags"]),
            # (the gallery holds four turbines)
            ("eco", ["battery", "mine"]),
            ("upgrades", ["missile2inv"]),
] + _S_MINE_GUARD + [
            ("eco", ["store"]),
            ("weapons", ["sniper"]),
            ("upgrades", ["turbine2", "turbine2", "missile2inv"]),
            ("eco", ["mine"]),
            ("upgrades", ["minigun", "mine2", "mine2"]),
            # then down towards a cannon (the user, 02.11.2026): the munitions plant in the back block, a storey under
            # the turbine gallery's front (-507..-372, 135 high like the deep fort's) and the cannon in its front cell
            # firing through two doors, as plan 3's late cannon
            ("tech", ["munitions"]),
            ("build", [(-2503, -372)]),
            ("struts", [((-2368, -507), (-2260, -507), "armour")]),
            _s_door_wall(-507, [-372]),
            ("weapons", ["cannon"]),
        ],
    },
}

# 5, Bastion on Stalactites (Vanilla-8's ideas, .dev/docs/bastion-plan.md, on the hanging frame of plan 4): one sniper
# first, every other weapon place an empty socket that a module fills when the AI's posture, the drawn tech branch and
# the storage say so. Front column (x -2503..-2368), one socket per row, barrel at the front door behind two door
# layers:
#   A1 -1200..-1098  anti-air machine gun (enemy missiles / rockets / mortars, or the posture)
#   B1 -1098..-997   the reactor's row: no weapon, armour and two wood layers (15.11.2026; the sniper, the first
#                    shot, stands in front of the mines in the pocket mouth, _SB_NEST)
#   A2 -997..-897    the starting machine gun's lane (sold first): a second anti-air machine gun against many missiles
#   B2 -897..-767    the second heavy weapon, no cannon (~370 from the reactor), a buzzsaw while no plant stands
#   C1 -767..-637    the first heavy weapon (~450 from the reactor)
#   D1 -507..-372    the third, a storey under the turbine gallery's front (plan 4's late cannon), ~650 away
# The turbines in their own hidden storey (the gallery, sandbags in its front cell before the first turbine), an energy
# shield in front of them against beams. Zones: Z0 the shield in front of the anchor row (the crumple zone; a third
# wood layer when it is hit), Z1 the socket front, Z2 the gallery, Z3 the neck (starting fort and back block top: what a
# player cuts), Z4 the back block's lower part. No mortar nest: the cave ceiling caps the arcs.
_SB_ROWS = _S_ROWS + [-372]
# The sniper in front of the mines (the user, 15.11.2026: not in front of the reactor, there metal and wood spam protect
# it best). It stands on the mine pocket's mouth floor, the starting fort's strut (-2500, -1500)-(-2400.17, -1498.31),
# at LinkT 0.63: its body x -2467..-2327 (half-width 70, 40 forward), clear of the mouth's armour post x -2500 behind
# it, its front against the shield's first layer x -2320, which becomes its door (-1590..-1500), the shield's slanted
# strut (-2320, -1590)-(-2500, -1650) its roof. Built first, before the shield; the shield names the same struts with
# the same materials (a later step with another material would rewrite them). A shell through it ends in the pocket
# (the mines, 150 HP, cheap to rebuild), no longer in the reactor.
# The second diagonal 131-133 of the anchor cell under the floor (x -2500..-2400, y -1500..-1350): the whole front
# column hangs on the mouth node 133, which sank 11 by 720 s in the first match (15.11.2026) and the game then refused
# the rebuilt sniper (CS_UNSTABLE, given up; side 2's mirror forts rebuilt theirs). physics.py: 133 sinks 8 instead
# of 12 with it (the rebuild still worked at 10).
_SB_NEST = ("struts", [
    ((-2500, -1350), (-2400.17, -1498.31), "bracing"),
    ((-2400.17, -1498.31), (-2320, -1500), "bracing"),
    ((-2320, -1500), (-2320, -1590), "door"),
    ((-2499.33, -1599.47), (-2500, -1650), "armour"),
    ((-2320, -1590), (-2500, -1650), "bracing"),
    ((-2320, -1590), (-2400.17, -1498.31), "bracing"),
])
_SB_SHIELD = ("struts", [((a, b, "door") if (a, b) == ((-2320, -1500), (-2320, -1590)) else (a, b, m))
                         for a, b, m in _S_SHIELD[1]])
# B1 (the reactor's row, -1098..-997) holds no weapon: its armour front and two wood layers in front of it (x -2318,
# -2268), each braced by a diagonal; nothing there opens a door or draws a shot onto the reactor
_SB_B1_SPAM = ("struts", [
    ((-2368, -1098), (-2318, -1098), "bracing"), ((-2368, -997), (-2318, -997), "bracing"),
    ((-2318, -1098), (-2318, -997), "bracing"), ((-2368, -1098), (-2318, -997), "bracing"),
    ((-2318, -1098), (-2268, -1098), "bracing"), ((-2318, -997), (-2268, -997), "bracing"),
    ((-2268, -1098), (-2268, -997), "bracing"), ((-2318, -1098), (-2268, -997), "bracing"),
])
# its second door (AP sniper) with the other second doors, after the store
_SB_NEST_OUTER = ("struts", [
    ((-2320, -1590), (-2280, -1590), "bracing"),
    ((-2280, -1590), (-2280, -1500), "door"),
    ((-2320, -1500), (-2280, -1590), "backbracing"),
])
_SB_WIND_ENERGY = 1500
STALACTITES_VARIANTS["bastion"] = {
    "title": "Bastion: one sniper, empty sockets filled by modules (posture, tech branch, storage), turbine gallery (Stalactites)",
    "shape": _union(_S_SHAPE, _box(-2653, -2368, -507, -372)),
    # the plants on the back block (only the drawn one is built), the upgrade centre on its own slot (MAP)
    "tech_slots": {"munitions": [((-3000, -637), (-2925, -637), 0.6)],
                   "factory": [((-3100, -767), (-3000, -767), 0.95)]},
    "shield": _SB_SHIELD,
    "cfg": {"rows": _SB_ROWS, "clear_boxes": ["munitions"],
            "weapon_struts": [((-2500, -1500), (-2400.17, -1498.31), 0.63, "sniper")], "struts_grid_create": True,
            # the doors cover every loadout a socket may get, and aim up for the shells' drop (Vanilla-8 tests 3, 5)
            "door_loadouts": True, "door_aim_up": {"default": 9, "cannon20mm": 12}, "door_aim_whole": ("cannon20mm",),
            # the second doors only after the economy (Vanilla-8 test 1: ~1120 metal in struts before the first sniper)
            "door_layers_late": True, "outer_door_rows": True, "door_layer_snap": True,
            # the tie of C1's and D1's outer doors in front of the turbine gallery: background, the wind passes
            "outer_bg_y": (-637, -492), "skeleton_braced_first": True,
            # the gallery's second cell split for two stacked sandbags between the first turbine and the others: a
            # cannon shell (700 damage, a turbine has 105) went on through the whole row, 3-4 turbines in one frame in
            # three of four matches (13./14.11.2026); now front sandbags 300, first turbine 105, these sandbags stop
            # the rest. Three turbines instead of four (no other storey has an open front for the wind)
            "split_cell": [(-2503, -637), (-2753, -637)],
            "sandbag_slots": [(0, "floor", 0.5), (0, "mid", 0.5), (1, "floor", 0.5), (1, "mid", 0.5)],
            # the struts on the hanging path to the first sniper that need no metal yet: the top front cell's slanted
            # front (it shields the anchor row) and the front door of A1 (empty until the enemy has missiles)
            "metal_late": {"after": "turbine", "struts": [((-2401, -1348), (-2368, -1200)), ((-2368, -1200), (-2368, -1098))]},
            # the heavy rows C1 and D1: three door columns one behind the other, each a door at barrel height with a
            # lower piece the AI makes armour unless a shot aimed down needs it (door_columns, CAI_DoorTrim); pivot:
            # the heavy modules' weapon at 0.08 of the cell floor; split: the lower piece 49 (a door's least length)
            "door_columns": [
                {"socket": "C1", "pivot": (-2492.2, -637), "split": -686, "front": ((-2368, -767), (-2368, -637)),
                 "outer": ((-2318, -767), (-2318, -637)), "x_new": -2268, "brace": (-2503, -637)},
                {"socket": "D1", "pivot": (-2492.2, -372), "split": -421, "front": ((-2368, -507), (-2368, -372)),
                 "outer": ((-2318, -491.53), (-2318, -372)), "x_new": -2268, "brace": (-2503, -372),
                 # its outer column's top hangs on two background struts (the gallery's wind): the new column hangs
                 # on C1's (background too)
                 "extra": [((-2268, -637), (-2268, -491.53), "backbracing"), ((-2318, -637), (-2268, -491.53), "backbracing")]}],
            "weapon_cells": [(-2503, -1098, "machinegun", 0.5),
                             (-2503, -897, "machinegun", 0.5), (-2503, -767, "cannon20mm", 0.12),
                             (-2503, -637, "cannon", 0.08), (-2503, -372, "cannon", 0.08)],
            "large_cells": [(-2503, -372, 0.08)]},
    "plan": [
        _SB_NEST,                                                   # the sniper's nest in the pocket mouth
        ("weapons", ["sniper"]),                                    # the first shot
        ("eco", ["mine"]),                                          # (the shield follows the first mine)
        # the other two mines before anything else that costs metal (the user's 1v1 of 15.11.2026: no heavy weapon in
        # 7 min, the second and third mine only at 225-257 s while the energy stood at its 5000 cap; +4 metal/s each)
        ("eco", ["mine", "mine"]),
        ("tech", ["workshop"]),
        # B1 in front of the reactor (its row): no weapon, a metal front and wood in front of it (B1_SPAM below)
        ("build", [(-2503, -997)]),
        _SB_B1_SPAM,
        # (15.11.2026: sandbags behind a sniper in B1 did not save the reactor and broke shieldB1's strut 151-155;
        # B1 now holds no weapon, so no shot aimed at B1 and its door opens no line onto the reactor)
        # the sockets of the first two heavy weapons on the way down to the gallery, empty
        ("build", [(-2503, -767, "cannon20mm"), (-2503, -637, "cannon")]),
        # the sandbags before the first turbine (Vanilla-8, 06.11.2026: else a player snipes it)
        ("defence", ["sandbags", "sandbags"]),
        ("eco", ["turbine"]),
        # the plants' cells in the back block (the drawn one is placed by its module) and the narrow column joining
        # the back block to the starting fort (75 wide: left to the final pass, the two had sagged apart and its
        # struts were 31-36 long, refused in physics.py), then the storage a plant needs before the other turbines:
        # the drawn plant comes as soon as the store stands
        ("build", [(-3100, -897), (-3000, -897), (-3100, -767), (-3000, -767), (-3000, -637), (-2925, -767), (-2850, -767), (-2925, -637),
                   (-2850, -637), (-2925, -507), (-2850, -507)]),
        ("eco", ["battery", "store"]),                              # 11 (the plants' "after" 12)
        # the second doors (1760 metal) only after the store: before it they held the store and with it the plant and
        # the first heavy weapon back by ~80 s (15.11.2026: store at 396 s, plant ~500 s, first cannon ~630 s)
        ("mark", ["door_layers"]),
        _SB_NEST_OUTER,
        ("defence", ["sandbags", "sandbags"]),                      # the gallery's second sandbag pair
        ("eco", ["turbine", "turbine"]),
        ("eco", ["battery"]),
        # the anti-air sockets, empty
        ("build", [(-2503, -1098, "machinegun"), (-2503, -897, "machinegun")]),
        # socket D1 under the gallery's front, empty (the plan's last cells)
        ("build", [(-2503, -372, "cannon")]),                       # 18
    ],
    "sockets": [
        {"name": "A1", "kind": "antiair", "cell": (-2503, -1098), "default": "machinegun"},
        {"name": "A2", "kind": "antiair", "cell": (-2503, -897), "default": "machinegun"},
        {"name": "B2", "kind": "mid", "cell": (-2503, -767), "default": "cannon20mm",
         "upgrade": ["cannon20mm", "laser", "firebeam"], "rank": 2},
        {"name": "C1", "kind": "direct", "cell": (-2503, -637), "default": "cannon20mm",
         "upgrade": ["cannon", "cannon20mm", "laser", "firebeam"], "rank": 1},
        {"name": "D1", "kind": "direct", "cell": (-2503, -372), "default": "cannon20mm",
         "upgrade": ["cannon", "cannon20mm", "laser", "firebeam"], "rank": 3},
    ],
    "loadouts": {"small": ["sniper"], "mid": ["cannon20mm", "laser", "firebeam"],
                 "direct": ["sniper", "cannon20mm", "laser", "firebeam", "cannon", "machinegun"]},
    # front strip (Vanilla-8, the player 04.11.2026; AI CAI_FrontStrip): the starting fort's two slanted armour struts
    # between the reactor and the front post become wood while metal is short early, armour again with the heavy weapons.
    # Each storey keeps metal: the front post 158-161 (armour) and 161-162 (door). physics.py and the cut test unchanged
    "front_strip": [((-2652.3, -1097.58), (-2602.72, -996.83)), ((-2602.72, -996.83), (-2653.08, -896.74))],
    "zones": [{"name": "Z0", "box": (-2400, -2200, -1700, -1200)},
              {"name": "Z1", "box": (-2503, -2250, -1200, -372)},
              {"name": "Z2", "box": (-3100, -2503, -637, -507)},
              {"name": "Z3", "box": (-3100, -2503, -1350, -897)},
              {"name": "Z4", "box": (-3100, -2503, -897, -637)}],
    "modules": [
        # anti-air: against missiles and rockets (and mortars, should a player try them under the ceiling), or when the
        # posture turns AntiAir / AntiArtillery; the second only against a missile fort
        {"name": "antiair", "socket": "A1", "loadout": "machinegun", "after": "end",
         "trigger": {"types": ("mortar", "mortar2") + gen_fort._V6_MISSILES, "count": 1,
                     "postures": ("AntiArtillery", "AntiAir")},
         "plan": [("device_on", [((-2503, -1098), (-2368, -1098), 0.5, "machinegun")])]},
        {"name": "antiair2", "socket": "A2", "loadout": "machinegun", "after": "end",
         "trigger": {"types": gen_fort._V6_MISSILES, "count": 3},
         "plan": [("device_on", [((-2503, -897), (-2368, -897), 0.5, "machinegun")])]},
        # the crumple zone: a third wood layer in front of the shield when it is hit, again while it keeps being hit
        {"name": "Z0shield", "zone": "Z0", "after": "end", "repeat": 3, "cooldown": 60,
         "trigger": {"zone": "Z0", "damage": 300},
         "plan": [("struts", [((-2280, -1500), (-2240, -1500), "bracing"), ((-2280, -1350), (-2240, -1350), "bracing"),
                              ((-2280, -1200), (-2240, -1200), "bracing"),
                              ((-2240, -1500), (-2240, -1350), "bracing"), ((-2240, -1350), (-2240, -1200), "bracing"),
                              ((-2280, -1500), (-2240, -1350), "bracing"), ((-2280, -1350), (-2240, -1200), "bracing")])]},
        # tech by chance (the AI's TECH first=): the drawn branch's plant as soon as the store stands, first in line
        {"name": "munitions", "after": 12, "trigger": {"branch": "guns", "built": "store", "time": 1},
         # the floor strut its box (170 high) reaches through becomes background bracing with it
         "swaps": [((-3000, -767), (-2925, -767), "backbracing")],
         "plan": [("tech", ["munitions"])]},
        {"name": "factory", "after": 12, "trigger": {"branch": "beams", "built": "store", "time": 1},
         "plan": [("tech", ["factory"])]},
        {"name": "store2", "after": "end", "trigger": {"time": 380, "surplus": {"metal": 500, "energy": 3500, "seconds": 15}},
         "plan": [("eco", ["store"])]},
        # batteries when the heavy weapons' shots cost more than the storage; on named floors behind the reactor (an eco
        # step took D1's back cell, inside a cannon's body)
        {"name": "battery4", "after": "end", "trigger": {"storage": True, "afford": True},
         "plan": [("device_on", [((-2850, -637), (-2753, -637), 0.5, "battery")])]},
        {"name": "battery5", "after": "end", "trigger": {"after": "battery4", "storage": True, "afford": True},
         "plan": [("device_on", [((-2850, -767), (-2753, -767), 0.5, "battery")])]},
        # the upgrade centre after the heavy weapons (Vanilla-8 test 11), its upgrades once it stands
        {"name": "upgrade", "after": "end", "trigger": {"time": 1, "heavy_done": True, "afford": True},
         "plan": [("tech", ["upgrade"])]},
        {"name": "upgrades", "after": "end", "cfg": {"prereq": {}}, "trigger": {"time": 1, "built": "upgrade", "energy_above": 6000},
         "plan": [("upgrades", ["mine2", "mine2"])]},
        # the turbines one at a time from 1500 energy (Vanilla-8's human match of 06.11.2026: 6000 locked the wind out),
        # each on its named strut (an upgrades step knows only its own module)
        {"name": "turbine2a", "after": "end", "cfg": {"prereq": {}},
         "trigger": {"time": 1, "built": "upgrade", "afford": True, "energy_above": _SB_WIND_ENERGY},
         "plan": [("device_on", [((-2653, -507), (-2503, -507), 0.5, "turbine2")])]},
        {"name": "turbine2c", "after": "end", "cfg": {"prereq": {}},
         "trigger": {"after": "turbine2a", "time": 1, "built": "upgrade", "afford": True, "energy_above": _SB_WIND_ENERGY},
         "plan": [("device_on", [((-2850, -507), (-2753, -507), 0.5, "turbine2")])]},
        {"name": "turbine4up", "after": "end", "cfg": {"prereq": {}},
         "trigger": {"after": "turbine2c", "time": 1, "built": "upgrade", "afford": True, "energy_above": _SB_WIND_ENERGY},
         "plan": [("device_on", [((-3100, -507), (-3000, -507), 0.5, "turbine2")])]},
        # the heavy weapons, by tech (Replace), far from the reactor first: C1, then B2, then D1
        {"name": "heavy1", "socket": "C1", "loadout": "cannon20mm", "after": "end", "replace": True,
         "trigger": {"tech": True, "afford": True}, "cfg": {"prereq": {}},
         "plan": [("device_on", [((-2503, -637), (-2368, -637), 0.08, "cannon20mm")])]},
        # a buzzsaw in the empty B2 while no plant stands (Vanilla-8, 07.11.2026): it shreds the enemy's wood
        {"name": "buzzsaw", "socket": "B2", "loadout": "buzzsaw", "after": "end", "replace": True,
         "trigger": {"types": ("turbine", "turbine2"), "count": 1, "time": 240, "built": "workshop", "no_tech": True,
                     "energy_above": 3200, "afford": True},
         # its blades hit background bracing too: the background diagonals between B2's two door layers become doors
         "swaps": [((-2368, -767), (-2318, -885.38), "door"), ((-2368, -897), (-2318, -767), "door")],
         "plan": [("device_on", [((-2503, -767), (-2368, -767), 0.5, "buzzsaw")])]},
        {"name": "heavy2", "socket": "B2", "loadout": "cannon20mm", "after": "end", "replace": True,
         "trigger": {"heavy": 1, "afford": True}, "cfg": {"prereq": {}},
         "plan": [("device_on", [((-2503, -767), (-2368, -767), 0.12, "cannon20mm")])]},
        {"name": "heavy5", "socket": "D1", "loadout": "cannon20mm", "after": "end", "replace": True,
         "trigger": {"after": "heavy2", "heavy_built": 2, "afford": True, "reserve": 300, "energy_above": 6000},
         "cfg": {"prereq": {}},
         "plan": [("device_on", [((-2503, -372), (-2368, -372), 0.08, "cannon20mm")])]},
        # an energy shield in front of the turbines when the enemy has beams (Vanilla-8 test 22: held 324 s): the
        # gallery's front cell's back post, behind the sandbags
        {"name": "shield1", "after": "end", "trigger": {"types": ("laser", "firebeam"), "count": 1},
         "plan": [("struts", [((-2503, -637), (-2503, -507), "shield")])]},
        # B1's row lines up with the reactor (y -997 / -998): a beam through B1's door went on through the sniper, the
        # wooden front post and the strip into the reactor (13.11.2026, T101's lasers took both enemy reactors that
        # way). The strip's slanted strut 151-155 spans the whole row between B1 and the reactor: it becomes a shield
        # (the wooden diagonal 158-155 nearer B1 reaches into the sniper's body box: its rebuild would be refused;
        # CAI_FrontStrip skips a strut that is neither armour nor wood, so the strip leaves the shield alone)
        {"name": "shieldB1", "after": "end", "trigger": {"types": ("laser", "firebeam"), "count": 1},
         "plan": [("struts", [((-2652.34, -1097.52), (-2603.57, -993.57), "shield")])]},
    ],
}


_filter_supported = gen_fort.Plan.filter_supported


def filter_supported_hanging(self):
    """require_support for a hanging fort (cfg "hanging"): the mirror of gen_fort's rule. A node is held if it is an
    original node, a foundation, or a bottom corner of a supported cell; a cell is supported if both its top corners
    are held, or if it lies in a horizontal run of at most max_bridge cells whose outer top corners are held. Each cell
    records the cells it hangs from (self.deps), which build_cell builds first: a gallery cell built sideways before
    the storeys above it hung off its neighbour alone (physics.py: sag 200, later struts 240-319 long, refused)."""
    if not self.cfg.get("hanging"):
        return _filter_supported(self)
    held = {ij: None for ij, n in self.nodes.items() if n[2] in ("orig", "found")}
    sup = set(self.orig_cells)
    for i, j in sup:
        held.setdefault((i, j + 1), None)
        held.setdefault((i + 1, j + 1), None)
    via = {}

    def hold_bottom(c):
        held.setdefault((c[0], c[1] + 1), c)
        held.setdefault((c[0] + 1, c[1] + 1), c)

    max_bridge = self.cfg.get("max_bridge", 3)
    changed = True
    while changed:
        changed = False
        for c in sorted(self.cells - sup, key=lambda c: c[1]):
            i, j = c
            if (i, j) in held and (i + 1, j) in held:
                sup.add(c)
                via[c] = [(i, j), (i + 1, j)]
                hold_bottom(c)
                changed = True
        for c in sorted(self.cells - sup):
            i, j = c
            if (i, j) not in held or (i - 1, j) in self.cells - sup:
                continue
            run = [c]
            while len(run) <= max_bridge and (run[-1][0] + 1, j) in self.cells - sup:
                run.append((run[-1][0] + 1, j))
            for k in range(len(run)):
                if k < max_bridge and (run[k][0] + 1, j) in held:
                    ends = [(i, j), (run[k][0] + 1, j)]
                    for x in run[:k + 1]:
                        sup.add(x)
                        via[x] = ends
                        hold_bottom(x)
                    changed = True
                    break
    # each corner a cell hangs from is held by the shallowest supported cell above it (or the starting fort)
    depth, best = {}, {}
    for c in sorted(via, key=lambda c: c[1]):
        for n in via[c]:
            if n not in best:
                hs = [h for h in ((n[0] - 1, n[1] - 1), (n[0], n[1] - 1)) if h in depth]
                best[n] = None if held.get(n, 0) is None or not hs else min(hs, key=lambda h: depth[h])
        depth[c] = 1 + max([depth[best[n]] if best[n] else 0 for n in via[c]])
    self.deps = {c: {best[n] for n in via[c]} - {None} for c in via}
    self.depth = depth
    dropped = self.cells - sup
    if dropped:
        self.cells -= dropped
        self.problems.append("%d unsupported cells omitted: %s" % (len(dropped), sorted(dropped)))


for _k in ("cannons", "laser", "rockets"):
    # the late spotter's cell (_S_SWARM_LATE): only a build step that keeps it for the sniper opens the lane cell
    _c = STALACTITES_VARIANTS[_k].setdefault("cfg", {})
    _c["weapon_cells"] = list(_c.get("weapon_cells", [])) + [(-2503, -897, "sniper", 0.5)]

for _v in STALACTITES_VARIANTS.values():
    # the starting machine gun is sold first (the player, 02.11.2026): the front column in front of it takes its line
    # of fire (the grid rebuilds its door 161-162 as the lane cell's wood post); the refund goes into the economy
    if _v.get("modules"):
        _shift_modules(_v)
    _v["plan"] = [("defence", ["sell:machinegun"])] + _shielded(_v["plan"], _v.get("shield"))


_ensure_node = gen_fort.Plan.ensure_node


def ensure_node_hanging(self, ij, via_material="bracing"):
    """ensure_node for a hanging fort (cfg "hanging"): a foundation on the underside is created only straight up from
    the node below it, which is built first (from its neighbours if need be). gen_fort's found_from_below falls back to
    a built neighbour beside the foundation; the first Stalactites-3 match (01.11.2026) refused that node, created along
    the rock from the starting fort's foundation (-3000, -1350) to (-3100, -1350), with CS_OBSTRUCTION, and the back
    block hanging on it never came (the AI stuck at plan action 12)."""
    n = self.nodes.get(ij)
    if not self.cfg.get("hanging") or n is None or n[2] != "found" or not (len(ij) == 2 and isinstance(ij[0], int)):
        return _ensure_node(self, ij, via_material)
    nid = self.node(ij)[0]
    if nid in self.built_nodes:
        return nid
    i, j = ij
    below = (i, j + 1)
    if below not in self.nodes or gen_fort.math.dist(self.nodes[below][1], self.nodes[ij][1]) > gen_fort.MAX_NEW_NODE:
        return None
    if self.ensure_node(below) is None:
        for k in (i - 1, i + 1):
            if (k, j + 1) in self.nodes:
                self.ensure_node((k, j + 1))
        if self.ensure_node(below) is None:
            return None
    src = self.nodes[below]
    p = self.nodes[ij][1]
    self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                        % (src[0], self._fmt(src[1]), nid, self._fmt(p), via_material))
    self.built_nodes.add(nid)
    self.note_node(src[0], nid, "found")
    self.links[frozenset((src[0], nid))] = via_material
    return nid


_door_span = gen_fort.Plan.door_span


def door_span_hanging(self, y_top, y_floor, y_hi, y_lo):
    """door_span, the door reaching cfg door_sag higher (hanging forts): the front column hangs further from the rock
    than the cell behind it and sags more. In the second Stalactites-3 match (01.11.2026) the cannon (-2653, -357)
    behind its lane never fired: its shot hit the armour above its door, cut to the shot +- 22.5 (rules.py and
    physics.py see the unloaded plan)."""
    span = _door_span(self, y_top, y_floor, y_hi - self.cfg.get("door_sag", 0), y_lo)
    if span is None:
        return None
    # an armour piece left above or below the door shorter than 45 is squeezed under the game's 37.5 once the fort
    # sags (Stalactites-1's 20mm doors, 97.5 of 135: 35 and 34 long in physics.py, refused): the door takes it
    top, bot = span
    if 0 < top - y_top < 45:
        top = y_top
    if 0 < y_floor - bot < 45:
        bot = y_floor
    return None if (top, bot) == (y_top, y_floor) else (top, bot)


_generate = gen_fort.Plan.generate


def metal_late(self):
    """cfg metal_late {"after": device, "struts": [(point A, point B), ...]}: these armour or door struts are built as
    wood, and a CREATE_LINK (which swaps a finished strut's material) gives them their metal right after the plan's
    first device of that kind. Stalactites-5: the hanging path to the first sniper runs through the top front cell
    (slanted armour) and the empty anti-air socket A1 (its door): ~480 of the ~1000 metal of struts before the first
    shot (Vanilla-8 test 1: 1120 before its sniper, far too slow)."""
    import re
    spec = self.cfg["metal_late"]
    acts = self.actions
    pts_of = lambda line: [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
    at = next((k for k, line in enumerate(acts) if "CREATE_DEVICE" in line and 'DeviceSaveName = "%s"' % spec["after"] in line), None)
    if at is None:
        self.problems.append("metal_late: no %s in the plan" % spec["after"])
        return
    swaps = []
    for pa, pb in spec["struts"]:
        k = next((k for k, line in enumerate(acts[:at]) if ("CREATE_LINK" in line or "CREATE_NODE" in line)
                  and len(pts_of(line)) >= 2 and {tuple(map(round, p)) for p in pts_of(line)[:2]} == {tuple(map(round, pa)), tuple(map(round, pb))}), None)
        m = re.search(r'MaterialSaveName = "(armour|door)"', acts[k]) if k is not None else None
        if not m:
            self.problems.append("metal_late: no armour or door strut %s-%s before the %s" % (pa, pb, spec["after"]))
            continue
        line = acts[k]
        acts[k] = line.replace(m.group(0), 'MaterialSaveName = "bracing"')
        ids = re.findall(r"OriginalNode[AB]Id = (\d+)", line)
        p = pts_of(line)
        swaps.append('{ Type = CREATE_LINK, OriginalNodeAId = %s, PosA = {x = %.2f, y = %.2f }, OriginalNodeBId = %s, PosB = { x = %.2f, y = %.2f }, MaterialSaveName = "%s" },'
                     % (ids[0], p[0][0], p[0][1], ids[1], p[1][0], p[1][1], m.group(1)))
    acts[at + 1:at + 1] = swaps
    if swaps:
        self.problems.append("metal_late: %d struts wood until the first %s" % (len(swaps), spec["after"]))


def door_columns(self):
    """cfg door_columns [{socket, pivot, split, front, outer, x_new, brace}]: tiny doors one behind the other in front of
    a weapon, the way a player builds them in front of cannons (the user's Stalactites screenshot, 14.11.2026: several
    door layers in the line of fire, each a short door at barrel height with metal below). Three door columns: the
    cell's front post, its outer door and a new column x_new; each is cut at split into an upper door (the barrel
    line, every shot up) and a lower piece the AI makes armour unless a shot aimed down needs it (CAI_DoorTrim, from
    FortDoorTrim). A door must be 49 long: in a 130-high cell the lower piece is 49, the upper 81. The lower pieces are
    built as armour (a swap costs metal: 15-100 each in the first match, 14.11.2026, early when metal is short). The cuts are held by background bracing (cannot be shot, stops no shot): the
    front post's cut to the cell's back corner (brace), the outer column's cut level to it, the new column's cut level
    to the outer one, with chords and diagonals to the outer column's ends. The top chord is background: as armour it
    cut the aim up to 12-14 degrees, and a low fort fires at the high one ~15.5 up (match 14.11.2026: the last two forts,
    one high, one low, could not kill each other)."""
    import re
    acts = self.actions
    pts_of = lambda line: [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
    ids_of = lambda line: [int(i) for i in re.findall(r"OriginalNode[AB]Id = (\d+)", line)]
    key = lambda p: (round(p[0]), round(p[1]))
    where, used = {}, set()
    for line in acts:
        for i, p in zip(ids_of(line), pts_of(line)):
            where.setdefault(key(p), (i, p))
            used.add(i)
    for m in getattr(self, "modules", []):
        for line in m.get("actions", []):
            used.update(ids_of(line) if isinstance(line, str) else [])
    nid = [max(used) + 1]
    def new(p):
        n = (nid[0], p)
        nid[0] += 1
        where[key(p)] = n
        return n
    def find(pa, pb):
        return next((k for k, line in enumerate(acts) if ("CREATE_LINK" in line or "CREATE_NODE" in line)
                     and len(pts_of(line)) >= 2 and {key(p) for p in pts_of(line)[:2]} == {key(pa), key(pb)}
                     and '"door"' in line), None)
    node = lambda a, p, mat: '{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { x = %.2f, y = %.2f }, OriginalNodeBId = %d, NewNodePos = { x = %.2f, y = %.2f }, MaterialSaveName = "%s" },' % (a[0], a[1][0], a[1][1], p[0], p[1][0], p[1][1], mat)
    link = lambda a, b, mat: '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {x = %.2f, y = %.2f }, OriginalNodeBId = %d, PosB = { x = %.2f, y = %.2f }, MaterialSaveName = "%s" },' % (a[0], a[1][0], a[1][1], b[0], b[1][0], b[1][1], mat)
    self.door_trim = []
    for spec in self.cfg["door_columns"]:
        (ft, ff), (ot, of), ys = spec["front"], spec["outer"], spec["split"]
        kf, ko = find(ft, ff), find(ot, of)
        if kf is None or ko is None or not all(key(p) in where for p in (ft, ff, ot, of, spec["brace"])):
            self.problems.append("door_columns %s: no front post or outer door" % spec["socket"])
            continue
        FT, FF, OT, OF, BR = (where[key(p)] for p in (ft, ff, ot, of, spec["brace"]))
        P, Q = new((ft[0], ys)), new((ot[0], ys))
        xn = spec["x_new"]
        T, R, B = new((xn, ot[1])), new((xn, ys)), new((xn, of[1]))
        # the outer column first (it comes later in the plan; replacing it first keeps kf valid)
        acts[ko:ko + 1] = [node(OT, Q, "door"), link(Q, OF, "armour"), None,
                           node(OT, T, "backbracing"), node(T, R, "door"), node(R, B, "armour"), link(B, OF, "armour"),
                           link(R, Q, "backbracing"), link(OT, R, "backbracing"), link(Q, B, "backbracing")]
        # extra (pa, pb, material): ties of the new column to the fort, right after it (D1's hangs on C1's)
        acts[ko + 10:ko + 10] = [link(where[key(pa)], where[key(pb)], mat) for pa, pb, mat in spec.get("extra", [])]
        # the front post: created as a node (its lower end keeps its id) or linked
        fl = acts[kf]
        if "CREATE_NODE" in fl:
            acts[kf:kf + 1] = [node(FT, P, "door"), node(P, FF, "armour")]
        else:
            acts[kf:kf + 1] = [node(FT, P, "door"), link(P, FF, "armour")]
        # the front post's cut braced to the cell's back corner as soon as that corner stands
        kb = next(k for k, line in enumerate(acts) if line and BR[0] in ids_of(line))
        acts.insert(max(kb, kf + 1) + 1, link(P, BR, "backbracing"))
        # the outer column's cut level to the front post's, and a diagonal in each panel between them (without, a
        # four-sided panel: physics.py, D1's outer block sagged 65)
        i = acts.index(None)
        acts[i:i + 1] = [link(Q, P, "backbracing"), link(FT, Q, "backbracing"), link(P, OF, "backbracing")]
        segs = [(a[1], b[1], a[0], b[0]) for a, b in ((FT, P), (P, FF), (OT, Q), (Q, OF), (T, R), (R, B))]
        self.door_trim.append({"socket": spec["socket"], "pivot": spec["pivot"], "segs": segs})


def generate_hanging(self, variant):
    """generate, then for a hanging fort (cfg "hanging") clear_recent_blockers. These passes insert and drop plan
    lines, so the modules' snapshot points are carried through them as marker lines and their Requires counted again
    on the final plan (Stalactites-5, the first hanging plan with modules)."""
    _generate(self, variant)
    marks = sorted(getattr(self, "snapshot_at", {}).items(), key=lambda x: -x[1])
    for name, n in marks:
        self.actions.insert(n, "-- MARK snapshot:%s" % name)
    if self.cfg.get("skeleton"):
        background_skeleton(self)
    if self.cfg.get("hanging"):
        keep_outer_doors(self)
        clear_recent_blockers(self)
    if self.cfg.get("metal_late"):
        metal_late(self)
    if self.cfg.get("door_columns"):
        door_columns(self)
    if marks:
        self.snapshot_at, n = {}, 0
        for line in self.actions:
            if line.startswith("-- MARK snapshot:"):
                self.snapshot_at[line[len("-- MARK snapshot:"):]] = n
            else:
                n += 1
        self.actions = [line for line in self.actions if not line.startswith("-- MARK ")]
        # module swaps once more: the strut may be one of the skeleton's diagonals (Stalactites-5's buzzsaw)
        missed = [p for p in self.problems if p.endswith(" to swap")]
        if missed:
            self.problems = [p for p in self.problems if p not in missed]
            again = [dict(m, swaps=[s for s in m["swaps"] if "module %s: no plan strut %s-%s to swap" % (m["name"], s[0], s[1]) in missed])
                     for m in variant.get("modules", []) if m.get("swaps")]
            self.module_swaps(dict(variant, modules=[m for m in again if m["swaps"]]))
        p0 = len(self.problems)
        self.module_requires()
        self.problems[p0:] = [p for p in self.problems[p0:] if p not in self.problems[:p0]]
    return self


def _seg_box(p, q, box):
    """True if the segment p-q passes through the inside of box (x0, x1, y0, y1)."""
    x0, x1, y0, y1 = box
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for pk, qk in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if pk == 0:
            if qk < 0:
                return False
            continue
        r = qk / pk
        if pk < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return False
    return t1 - t0 > 1e-6


def _device_boxes(d, cx, y0):
    """A device's box (centre x cx on a strut at height y0), and for a direct-fire weapon its line of fire: barrel
    height +- 15, 420 ahead (the line clear_recent_blockers keeps free)."""
    w, h = rules.SIZE.get(d, (40, 40))
    out = [(cx - w / 2, cx + w / 2, y0 - rules.BOX_TOP.get(d, h), y0)]
    if d in gen_fort.DIRECT_WEAPONS:
        yb = y0 - gen_fort.BARREL_H.get(d, 40)
        out.append((cx, cx + 420, yb - 15, yb + 15))
    return out


def background_skeleton(self):
    """cfg skeleton: every cell (two nearly vertical posts side by side between the same two floors) gets both
    diagonals as background bracing: a foreground diagonal becomes background bracing, the free one is added right
    after the cell's last strut. Background bracing cannot be shot, so a cut through every foreground strut of a storey
    leaves the fort below hanging on the diagonals (fourth Stalactites-3 match, 01.11.2026: the starting fort's bottom
    storey was cut and everything below fell; `gen_hang.py cut` checks it). Left out: diagonals through a device's
    box (rules.BOX_TOP / SIZE, also devices built later), a direct-fire weapon's line of fire (_device_boxes) or a cfg
    skeleton_keepout box, and longer than MAX_LINK."""
    import re
    acts = self.actions
    link_re = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
    pos = dict(self.orig)
    made = {n: -1 for n in self.orig}            # node -> action creating it (-1: starting fort)
    links = {}                                    # pair -> (action index, material)
    boxes = [tuple(b) for b in self.cfg.get("skeleton_keepout", [])]
    for k, line in enumerate(acts):
        m = link_re.search(line)
        pts = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
        if "CREATE_DEVICE" in line and "LinkT" in line and len(pts) >= 2:
            d = re.search(r'DeviceSaveName = "(\w+)"', line).group(1)
            a, b = pts[:2]
            lt = float(re.search(r"LinkT = (-?[\d.]+)", line).group(1))
            cx, y0 = a[0] + lt * (b[0] - a[0]), a[1] + lt * (b[1] - a[1])
            boxes += _device_boxes(d, cx, y0)
            continue
        if not m or len(pts) < 2 or "DESTROY_DEVICE" in line:     # a sale (sell:) is no strut
            continue
        a, b = int(m.group(1)), int(m.group(2))
        pos.setdefault(a, pts[0])
        if "CREATE_NODE" in line:
            pos[b] = pts[1]
            made.setdefault(b, k)
        else:
            pos.setdefault(b, pts[1])
        mat = re.search(r'MaterialSaveName = "(\w+)"', line).group(1)
        links[frozenset((a, b))] = (k, mat)
    # the starting fort's struts and devices (map .spr; nodes no plan names, id 90000+, cannot be used)
    import physics
    start = physics.load_startfort(self.cfg["spr_map"], None, self.orig)
    for a, b, mat, rest in (start.links.values() if start else ()):
        if a in self.orig and b in self.orig:
            links.setdefault(frozenset((a, b)), (-1, mat))
    for d, a, b, lt in (start.devices if start else ()):
        if a in start.pos and b in start.pos:
            pa, pb = start.pos[a], start.pos[b]
            cx, y0 = pa[0] + lt * (pb[0] - pa[0]), pa[1] + lt * (pb[1] - pa[1])
            boxes += _device_boxes(d, cx, y0)
    posts = []
    for pair, (k, mat) in links.items():
        a, b = tuple(pair)
        if a in pos and b in pos and abs(pos[a][0] - pos[b][0]) < 15 and abs(pos[a][1] - pos[b][1]) > 60:
            top, bot = (a, b) if pos[a][1] < pos[b][1] else (b, a)
            posts.append((top, bot, k))
    edits, added = {}, []
    for t1, b1, k1 in posts:
        for t2, b2, k2 in posts:
            x1, x2 = pos[t1][0], pos[t2][0]
            if not (x1 < x2 and abs(pos[t1][1] - pos[t2][1]) < 15 and abs(pos[b1][1] - pos[b2][1]) < 15):
                continue
            if any(x1 + 5 < pos[t][0] < x2 - 5 and abs(pos[t][1] - pos[t1][1]) < 15 and abs(pos[b][1] - pos[b1][1]) < 15
                   for t, b, _ in posts):
                continue                          # another post between: not one cell
            for p_, q_ in ((t1, b2), (t2, b1)):
                pair = frozenset((p_, q_))
                if any(_seg_box(pos[p_], pos[q_], bx) for bx in boxes):
                    continue
                if pair in links:
                    k, mat = links[pair]
                    if mat == "bracing" and k >= 0:
                        edits[k] = acts[k].replace('"bracing"', '"backbracing"')
                    continue
                if math.dist(pos[p_], pos[q_]) > gen_fort.MAX_LINK:
                    continue
                after = max(k1, k2, made.get(p_, -1), made.get(q_, -1))
                pa, pb = pos[p_], pos[q_]
                added.append((after, '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {x = %.2f, y = %.2f }, '
                              'OriginalNodeBId = %d, PosB = { x = %.2f, y = %.2f }, MaterialSaveName = "backbracing" },'
                              % (p_, pa[0], pa[1], q_, pb[0], pb[1])))
                links[pair] = (after, "backbracing")
    # skeleton_levels {y: n}: up to n background hangers across height y between any two nodes the plan can name (the
    # starting fort is a zigzag truss without posts: no cells), near-vertical first, spread over the width
    hangers = 0
    for y, want in sorted(self.cfg.get("skeleton_levels", {}).items()):
        have = [pair for pair, (k, mat) in links.items() if mat == "backbracing"
                and all(n in pos for n in pair) and (pos[min(pair)][1] - y) * (pos[max(pair)][1] - y) < 0]
        xs = [sum(pos[n][0] for n in pair) / 2 for pair in have]
        use = {}
        cands = []
        for a in pos:
            for b in pos:
                if not (pos[a][1] < y < pos[b][1]) or frozenset((a, b)) in links:
                    continue
                L = math.dist(pos[a], pos[b])
                if not (60 < L <= gen_fort.MAX_LINK) or abs(pos[a][0] - pos[b][0]) > 0.8 * (pos[b][1] - pos[a][1]):
                    continue
                if any(_seg_box(pos[a], pos[b], bx) for bx in boxes):
                    continue
                cands.append((abs(pos[a][0] - pos[b][0]) - (pos[b][1] - pos[a][1]) / 4, a, b))
        n = 0
        for _, a, b in sorted(cands):
            if n >= want:
                break
            xm = (pos[a][0] + pos[b][0]) / 2
            if any(abs(xm - x) < 45 for x in xs) or use.get(a, 0) >= 2 or use.get(b, 0) >= 2:
                continue
            after = max(made.get(a, -1), made.get(b, -1))
            # skeleton_braced_first (Stalactites-5): a hanger nearly in line (< 20 degrees) with the strut its node was just
            # created by waits until that node hangs on a second plan strut: right after the creation the two held it
            # like one, and it swung 33 sideways before the next strut fixed it there (physics.py: the narrow cells
            # beside it squeezed to 35, refused)
            if self.cfg.get("skeleton_braced_first"):
                for nd, other in ((a, b), (b, a)):
                    kc = made.get(nd, -1)
                    mc = link_re.search(acts[kc]) if kc >= 0 else None
                    src = int(mc.group(1)) if mc else None
                    if src is None or src not in pos:
                        continue
                    u = (pos[src][0] - pos[nd][0], pos[src][1] - pos[nd][1])
                    v = (pos[other][0] - pos[nd][0], pos[other][1] - pos[nd][1])
                    cos = (u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v) or 1)
                    if cos > math.cos(math.radians(20)):
                        later = sorted(kk for pair, (kk, mat_) in links.items() if nd in pair and kk > kc)
                        if later:
                            after = max(after, later[0])
            pa, pb = pos[a], pos[b]
            added.append((after, '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {x = %.2f, y = %.2f }, '
                          'OriginalNodeBId = %d, PosB = { x = %.2f, y = %.2f }, MaterialSaveName = "backbracing" },'
                          % (a, pa[0], pa[1], b, pb[0], pb[1])))
            links[frozenset((a, b))] = (after, "backbracing")
            xs.append(xm)
            use[a] = use.get(a, 0) + 1
            use[b] = use.get(b, 0) + 1
            n += 1
            hangers += 1
    for k, line in edits.items():
        acts[k] = line
    # struts between starting-fort nodes come after the footing (the hub, node 10000): it stays the plan's first step
    hub = [k for k, line in enumerate(acts[:20]) if re.search(r"OriginalNode[AB]Id = 10000,", line)]
    floor = max(hub) if hub else -1
    added = [(max(after, floor), line) for after, line in added]
    for after, line in sorted(added, key=lambda x: -x[0]):
        acts.insert(after + 1, line)
    if edits or added:
        self.problems.append("skeleton: %d diagonals made background, %d background diagonals added"
                             % (len(edits), len(added)))


def keep_outer_doors(self):
    """The generator ties the outer door layers of weapons one above the other with armour (door_layers); with full
    doors in stacked rows (door_sag) the tie is the next row's outer door itself, and the CREATE_LINK swaps it to armour
    (Stalactites-1: the lower cannon's second door). A later armour copy of a door is dropped. Vertical armour in the
    outer door column (x -2318) in front of a lane cell becomes a door (the starting machine gun fires through it)."""
    import re
    acts = self.actions
    pair_re = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
    doors, drop = set(), []
    for k, line in enumerate(acts):
        m = pair_re.search(line)
        if not m or not ("CREATE_LINK" in line or "CREATE_NODE" in line):
            continue
        pair = frozenset((int(m.group(1)), int(m.group(2))))
        if '"door"' in line:
            doors.add(pair)
        elif '"armour"' in line and "CREATE_LINK" in line and pair in doors:
            drop.append(k)
    lanes = [y for x, y in self.cfg.get("lane_cells", [])]
    # outer_door_rows (Stalactites-5): also an armour tie across the barrel height of any front weapon row (the tie of
    # B1's and B2's outer doors crossed socket A2's row)
    rows = [y for x, y, *_ in self.cfg.get("weapon_cells", []) if abs(x + 2503) < 3] if self.cfg.get("outer_door_rows") else []
    for k, line in enumerate(acts):
        pts = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
        if '"armour"' in line and len(pts) >= 2 and all(abs(p[0] + 2318) < 3 for p in pts[:2]) and (
                any(abs(max(pts[0][1], pts[1][1]) - y) < 3 for y in lanes)
                or any(min(pts[0][1], pts[1][1]) < y - 40 < max(pts[0][1], pts[1][1]) for y in rows)):
            acts[k] = line.replace('"armour"', '"door"')
        # outer_bg_y (y0, y1): an armour tie in the outer door column within these heights becomes background bracing
        # (Stalactites-5: the tie from C1's outer door to D1's stood in front of the turbine gallery, 0 % wind on the right)
        elif '"armour"' in line and len(pts) >= 2 and all(abs(p[0] + 2318) < 3 for p in pts[:2]) and self.cfg.get("outer_bg_y") \
                and all(self.cfg["outer_bg_y"][0] - 3 <= p[1] <= self.cfg["outer_bg_y"][1] + 3 for p in pts[:2]):
            acts[k] = line.replace('"armour"', '"backbracing"')
    for k in reversed(drop):
        del acts[k]
    if drop:
        self.problems.append("%d armour copies of outer doors dropped" % len(drop))


def clear_recent_blockers(self):
    """Solid struts in a direct-fire weapon's line of fire that the plan builds shortly before the weapon (within
    SWAP_WINDOW actions) become background bracing (armour: a door). rules.py takes them as recessed by the game when
    the weapon is placed, but a strut still under construction is not recessed: in the first Stalactites-3 match
    (01.11.2026) the post x -2503 between each EMP rocket and its lane, built 3 actions before the rocket, stayed solid
    and neither rocket fired once in 9 minutes (42 smoke shells fired as their cover). Struts built after the weapon
    are never recessed and are cleared too (door_sag's full doors tie the outer door layers of stacked rows with
    armour, in front of a row whose layer is skipped)."""
    import re
    acts = self.actions
    pos = dict(self.orig)
    for line in acts:
        ids = [int(x) for x in re.findall(r"OriginalNode[AB]Id = (\d+)", line)]
        pts = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
        for i, q in zip(ids, pts):
            pos.setdefault(i, q)
    hit = set()
    for k, line in enumerate(acts):
        m = re.search(r'DeviceSaveName = "(\w+)"', line)
        if not (m and "CREATE_DEVICE" in line and m.group(1) in gen_fort.DIRECT_WEAPONS and "LinkT" in line):
            continue
        a, b = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)][:2]
        t_ = float(re.search(r"LinkT = (-?[\d.]+)", line).group(1))
        px, py = a[0] + t_ * (b[0] - a[0]), a[1] + t_ * (b[1] - a[1])
        for j in range(max(0, k - self.SWAP_WINDOW), len(acts)):
            sj = acts[j]
            if not ("CREATE_LINK" in sj or "CREATE_NODE" in sj) or not re.search(r'"(bracing|armour)"', sj):
                continue
            ids = [int(x) for x in re.findall(r"OriginalNode[AB]Id = (\d+)", sj)]
            if len(ids) != 2 or ids[0] not in pos or ids[1] not in pos:
                continue
            (x1, y1), (x2, y2) = pos[ids[0]], pos[ids[1]]
            bh = gen_fort.BARREL_H.get(m.group(1), 40)  # the weapon's barrel height above its strut (machine guns 40)
            for h in (bh - 10, bh, bh + 10):
                y = py - h
                if y1 != y2 and (y1 - y) * (y2 - y) <= 0:
                    x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    if px < x < px + 420:
                        hit.add(j)
    for j in hit:
        acts[j] = acts[j].replace('"bracing"', '"backbracing"').replace('"armour"', '"door"')
    if hit:
        self.problems.append("%d struts built shortly before or after a weapon in its line of fire made background bracing"
                             % len(hit))


def register():
    """Adds the map and its variants to gen_fort (and so to physics.py, which reads gen_fort.MAPS), and the hanging
    support rule and foundation building to gen_fort.Plan (only maps with cfg "hanging" use them)."""
    gen_fort.MAPS["Stalactites"] = MAP
    gen_fort.STALACTITES_VARIANTS = STALACTITES_VARIANTS
    gen_fort.Plan.filter_supported = filter_supported_hanging
    gen_fort.Plan.ensure_node = ensure_node_hanging
    gen_fort.Plan.generate = generate_hanging
    gen_fort.Plan.door_span = door_span_hanging


CUT_YS = [-1275, -1150, -1047, -947, -830, -695, -560, -425, -290]   # mid-storey heights of the deep and shallow forts


def cut_test(paths, ys=CUT_YS):
    """A player cuts a hanging fort off the rock (fourth Stalactites-3 match, 01.11.2026: the starting fort's bottom
    storey -997..-897 failed from the front post to the back block in 1.6 s, everything below fell). For each height y:
    the plan is built (physics.py replay), every foreground strut crossing y is removed (background bracing cannot be
    shot), and the rest is settled. HOLDS: nothing detached and no strut breaks; else the devices that fall."""
    import physics
    from fortplan import parse_plan
    terrain = physics.load_terrain("Stalactites")
    falls = 0
    for path in paths:
        header, actions = parse_plan(path)
        fort = physics.load_startfort("Stalactites", terrain,
                                      {n: p for n, p in physics.node_positions(actions).items() if n < 10000})
        rp = physics.Replay(fort, terrain).run(actions)
        print(os.path.basename(path))
        for y in ys:
            f = rp.f.copy()
            cut = [k for k, (a, b, mat, rest) in f.links.items() if mat != "backbracing"
                   and (f.pos[a][1] - y) * (f.pos[b][1] - y) < 0]
            for k in cut:
                f.links.pop(k)
            r, broken = physics.settle(f, max_breaks=60)
            adj = {n: set() for n in f.pos}
            for a, b, _, _ in f.links.values():
                adj[a].add(b)
                adj[b].add(a)
            held, todo = set(f.fixed), list(f.fixed)
            while todo:
                for m in adj[todo.pop()]:
                    if m not in held:
                        held.add(m)
                        todo.append(m)
            fall = sorted(d[0] for d in f.devices if d[1] not in held or d[2] not in held)
            ok = not fall and not broken and r.converged
            falls += not ok
            print("  cut y %5d: %2d struts cut, %s%s" % (y, len(cut), "HOLDS" if ok else "FALLS",
                  "" if ok else " (%d broken, %d devices fall: %s)" % (len(broken), len(fall), ",".join(fall))))
    print("cut test: %d falls" % falls)


def main():
    register()
    here = os.path.dirname(os.path.abspath(__file__))
    data = os.path.normpath(os.path.join(here, "..", "..", "..", "..", ".."))
    if len(sys.argv) > 1 and sys.argv[1] == "physics":
        import physics
        sys.argv = [sys.argv[0], "check"] + sys.argv[2:]
        return physics.main()
    if len(sys.argv) > 1 and sys.argv[1] == "cut":
        return cut_test(sys.argv[2:])
    sys.argv = [sys.argv[0], "--maps", os.path.join(data, "maps"), "--map", "Stalactites", "--start-number", "1"] + sys.argv[1:]
    gen_fort.main()


if __name__ == "__main__":
    main()
