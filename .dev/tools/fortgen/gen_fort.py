#!/usr/bin/env python3
"""FORT 9000 - generator for new Forts AI build plans (fort-t1f1-<map>-<no>.lua).

Idea:
  * Read terrain from the .fwe map (polygons).
  * Take the starting fort (original nodes) from an existing plan of the map.
  * Lay a grid of cells (approx. 100 x 110) over the building area. Grid points near
    original nodes are snapped to them, points inside rock become foundations on
    the rock surface or are dropped.
  * A variant (archetype) chooses which cells are built (shape), which weapons,
    economy and tech go where, and in which order.
  * The front (facing the enemy) is armoured, doors go in front of direct-fire weapons,
    background roofs over mortars. Diagonals in device cells are background braces.
  * Checks: nodes not in rock, links not through rock and not too long,
    build order (every node is created from an already built node),
    tech prerequisites (workshop before mortar, etc.).

The AI executes plans robustly: what does not work, it skips after a few
attempts ("frustration"). A slightly faulty plan therefore does not break the game.
"""
import argparse
import copy
import math
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fwe import read_blocks            # noqa: E402
from terrain import Terrain              # noqa: E402
from fortplan import parse_plan, parse_lines, node_positions, format_modules, module_requires  # noqa: E402
import rules  # noqa: E402

MAX_LINK = 205          # struts between existing nodes (the game allows StandardMaxLinkLength = 218)
GAME_MAX_LINK = 218     # StandardMaxLinkLength: only for struts listed in long_struts
MAX_NEW_NODE = 150     # StandardMaxLength: a new node can be at most this far from the node it is built from
MIN_LINK = 45
MIN_STRUT = 37.5        # StandardMinLength: the shortest strut the game allows
DOOR_MIN = 49           # the shortest door (MinLength of door in building_materials.lua)
# direct-fire weapons whose door is cut to the shot (split_doors): barrel height above the strut (the RecessionBox
# offset of the weapon file) and barrel length
# not the buzzsaw: in Bastion it stands in a socket whose door is cut for the 20mm that follows it (a split door cut for the
# buzzsaw reached into the 20mm's body); the 20mm's whole-post door covers its barrel (65 up)
DOOR_WEAPONS = {"sniper", "sniper2", "cannon", "cannon20mm", "laser", "rocketemp", "rocket", "firebeam"}
# rockets: weapon_pack's rocket.lua / rocketemp.lua (RecessionBox Offset y -65, BarrelLength 60); firebeam:
# weapon_pack's firebeam.lua (Offset y -60, BarrelLength 58, like the laser); buzzsaw (dlc1_weapons, packed): measured
# in the game with GetDeviceValue (Offset y -65, BarrelLength 60, 07.11.2026)
BARREL_H = {"sniper": 50, "sniper2": 50, "cannon": 70, "cannon20mm": 60, "laser": 60, "rocketemp": 65, "rocket": 65,
            "firebeam": 60, "buzzsaw": 65}
BARREL_LEN = {"sniper": 100, "sniper2": 100, "cannon": 100, "cannon20mm": 100, "laser": 58, "rocketemp": 60, "rocket": 60,
              "firebeam": 58, "buzzsaw": 60}
# door_layers: the AP sniper (PenetrationDamage 600) shoots through one door (400 HP) and destroyed 8 EMP rockets
# behind single short doors (2v2 match 28.10.2026); a player's cannons stood behind three short doors in a row.
# Each further door layer stands this far in front of the last one (at least MIN_STRUT, the armour joining them)
DOOR_LAYER_GAP = 50
DIRECT_WEAPONS = {"machinegun", "minigun", "sniper", "sniper2", "cannon", "cannon20mm", "laser",
                  "flak", "shotgun", "rocketemp", "rocket", "firebeam", "buzzsaw"}
# the smoke bomb launcher (dlc_smokebomb) stands on top like a mortar: the game's own plans (Mountain King 3v3)
# put it on the highest storey
LOBBED_WEAPONS = {"mortar", "mortar2", "smokebomb"}
LARGE = {"cannon", "cannon20mm", "laser"}
TECH = {"workshop", "factory", "upgrade", "munitions", "armoury"}
# weapon_pack: flak and EMP rockets need the armoury, shotgun (flak) and rocket (EMP rocket) are their upgrades;
# the smoke bomb follows the armoury in the game's own plans (Crevice-Howie: armoury is its only tech)
PREREQ = {"mortar": "workshop", "factory": "workshop", "cannon": "factory", "laser": "factory", "firebeam": "factory",
          "minigun": "upgrade", "sniper2": "upgrade", "mortar2": "upgrade", "mine2": "upgrade", "turbine2": "upgrade",
          "flak": "armoury", "rocketemp": "armoury", "smokebomb": "armoury", "shotgun": "upgrade", "rocket": "upgrade",
          "missile": "workshop", "missileinv": "workshop", "missile2": "upgrade", "missile2inv": "upgrade",
          "buzzsaw": "workshop"}
UPGRADE_OF = {"minigun": "machinegun", "sniper2": "sniper", "mortar2": "mortar", "mine2": "mine", "turbine2": "turbine",
              "shotgun": "flak", "rocket": "rocketemp", "missile2": "missile", "missile2inv": "missileinv"}
# tall devices: their box reaches 112 (rockets) to 118 (flak, shotgun) above the strut (rules.BOX_TOP; the smoke
# bomb is assumed like a turbine, 127); on a floor they need a storey at least this high, like a turbine
TALL = {"rocketemp", "rocket", "flak", "shotgun", "smokebomb"}
TALL_MIN_H = 125
# weapons that destroy themselves after a few shots (the buzzsaw: three volleys): they fill a socket for a while and never
# stand for it, so a socket's loadouts are tested in the place of its lasting weapon (tag_sockets)
SINGLE_USE = {"buzzsaw"}

def _point_on_segment(p, a, b, tol=4.0):
    """p lies on the strut a-b (closer than tol, not at its ends)."""
    if a is None or b is None:
        return False
    length = math.dist(a, b)
    if length < 1:
        return False
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
    return tol < t < length - tol and abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) < tol


def _segment_hits_box(p, q, box):
    """True if the segment p-q passes through the box (x0, x1, y_top, y_bottom), sampled every ~2 units."""
    x0, x1, yt, yb = box
    n = max(2, int(math.dist(p, q) / 2))
    for k in range(n + 1):
        x, y = p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n
        if x0 < x < x1 and yt < y < yb:
            return True
    return False


# ----------------------------------------------------------------------------- Map configuration

MAPS = {
    "Abyss": {
        "base_plan": "fort-t1f1-Abyss-1.lua",
        "fwe": "Abyss.fwe",
        "cols": [-2500, -2400, -2300, -2200, -2100, -2000, -1900, -1800, -1700],
        "rows": [-846, -746, -628, -502, -392, -250, -95, 5, 106, 206, 305, 405, 500, 600],
        "reactor": (-1995, 60),
        "snap": 45,
        "ground_snap": 25,
        # cliff ledge at y=-750 left of the tower (test match 24.10.2026: the foundation (-2199,-746) built straight
        # down from the roof node above and the roof node (-2300,-846) built up from that foundation were refused
        # with CS_OBSTRUCTION, the AI stalled for 5 minutes; the AI places a node at its source's current position
        # plus the offset, so a source that sagged puts a foundation into the rock). Build like the game's Abyss-1:
        # foundations from the storey below, else diagonally from above, never straight down; nodes above the
        # ground not from foundations (roof nodes along the roof); other new nodes at least rock_clear from the rock
        "found_from_below": True,
        "no_build_from_found": True,
        "rock_clear": 30,
        # proven slots from the original plan: (node A, node B, LinkT); nodes given as positions
        "tech_slots": {
            "workshop": [((-2001, 305), (-1901, 309), 0.05)],
            "upgrade": [((-2097, 3), (-1997, 5), 0.94)],
            "factory": [((-2002, 405), (-1901, 405), 0.94)],
            # weapon_pack's ToGA1 armoury slot (shifted by -500; the munitions plant has the same size), moved
            # to 0.3: the workshop at 0.05 on the strut to the right reaches over the shared node
            "munitions": [((-2100, 300), (-2001, 305), 0.3)],
            # the same slot for the armoury (same size; no plan builds both)
            "armoury": [((-2100, 300), (-2001, 305), 0.3)],
        },
        # starting-fort nodes the base plan does not name (spr.py; the game finds a plan's node by its position)
        "spr_nodes": {312: (-2100.0, 150.0), 314: (-2100.0, 300.0)},
        # the triangles the starting fort leaves open over the tech slots (cover_tech covers only grid cells; Michael,
        # 01.11.2026: tech must not be visible): the workshop's top left corner (no post 313-314 at x -2100), the
        # armoury's (Abyss-5, 170 high: also 312-313 and the triangle 296-312-286 over it), and the upgrade centre's
        # top right on Abyss-3/-5 (the starting fort's top storey ends in the diagonal 308-302)
        "tech_cover": {
            "workshop": [((-2100, 200), (-2100, 300), "backbracing")],
            "armoury": [((-2100, 200), (-2100, 300), "backbracing"), ((-2100, 150), (-2100, 200), "backbracing"),
                        ((-2096.88, 2.63), (-2100, 150), "backbracing")],
            "upgrade": [((-1896.89, 6.05), (-1897, -96), "backbracing"),
                        ((-1897, -96), (-1997.13, -95.86), "backbracing")],
        },
        # weapon_pack is always installed: cannons and 20mm cannons need the munitions plant
        "prereq": {"cannon": "munitions", "cannon20mm": "munitions", "munitions": "workshop"},
        "eco_slots": [((-2100, 200), (-1998, 206), 0.51), ((-2100, 400), (-2002, 405), 0.46),
                      ((-1998, 206), (-1898, 210), 0.52), ((-2100, 500), (-2002, 500), 0.55),
                      ((-2002, 500), (-1902, 500), 0.47)],
        # ground mines: position + chain of nodes that must exist beforehand (positions)
        "mines": [
            {"ground": (-2223.44, 650.0), "chain": [(-2100, 500), (-2100, 600), (-2150, 650)]},
            {"ground": (-2271.2, -750.0), "needs": [(-2200, -750)]},
            {"ground": (-2398.8, -750.0), "needs": [(-2300, -750)]},
            {"ground": (-2526.4, -750.0), "needs": [(-2400, -750)]},
        ],
        "header": "FortTeam = 1; FortId = 1; FortPos = { x = -1995.335815, y = 106.206329 }; ",
    },
    "Vanilla": {
        # template map: starting fort comes from ai/forts/vanilla/mid (shared with Penguin, Caverns, ...)
        "plan_dir": "ai/forts/vanilla/mid",
        "base_plan": "fort-t1f1-Template-1.lua",
        "fwe": "Vanilla.fwe",
        # the tower stands on two foundations that move apart (the back block and the starting fort): built
        # column by column, its front part went up to the roof alone and the back part after it, and the seam
        # between them came last (test matches: the two parts leaned apart, the seam cells were squeezed).
        # Cells above base_y (the tower) are built storey by storey: none above the first `storeys` storeys
        # before those are complete over the whole width, and later none more than `storeys` storeys above
        # the highest complete one (connect_tower)
        "tower_connect": {"base_y": 205, "storeys": 2},
        # after the first mine, the inner metal layer in front of the reactor (diagonal (-2892,411)-(-2943,312)
        # and post (-2943,312)-(-2945,206); the outer armour shell at x -2845 stays) is rebuilt as wood bracing:
        # the refunded metal speeds up the start (starting-fort node ids of fort-t1f1-Template-1.lua)
        "rebrace_after_mine": [(50, 53), (53, 55)],
        "solid_minus1": True,          # blocks with id -1 are rock here
        # front column at -2945/-2845 = the prow of the starting fort (rock ends at x=-2900, nothing beyond -2845)
        # back columns -3600..-3400: room for turbines and eco behind the fort (the rock ends at -3600)
        # front column at -2945/-2845 = the prow of the starting fort (rock ends at x=-2900, nothing beyond -2845)
        "cols": [-3600, -3500, -3400, -3300, -3200, -3100, -3000, -2945, -2845],
        # from the starting fort's roof (y=205) upwards the columns follow its posts at -3093 and -2945, like
        # the game's own Template-1: the weapon column is one 155-wide cell, no node mid-span on the roof beam
        # (test matches: a wall at -3000 on that beam sagged, cannons failed with CS_UNSTABLE)
        "upper_y": 205,
        "cols_upper": [-3600, -3500, -3400, -3300, -3200, -3100, -2945, -2845, -2745],
        "rows": [-395, -295, -195, -95, 5, 105, 205, 308, 405, 503, 602, 700],
        "reactor": (-3040, 305),
        "keepout": [(-3140, -2900, 205, 405),    # reactor + frame: no cells
                    (-2945, -2745, 205, 310)],   # prow of the starting fort (the grid changes columns at y=205)
        # the rock ends at x=-2900: no cells hanging beyond the cliff without foundations
        "require_support": True,
        # rules from the guide "How to be a PRO at Vanilla Forts": crossbraced lower layers,
        # build from the bottom up, no heavy metal roof
        # every cell crossbraced (|X|): the weapon tower stands on solid storeys (test match: an open
        # turbine storey under the weapons was the breaking point, one hit dropped the whole upper block)
        "crossbrace_y": -1000,
        "crossbrace_late_y": 405,      # ... but above the lower layers only in a final pass (weapons first)
        "crossbrace_now_x": -3100,     # ... except the front weapon column and the prow
        "bottom_up": True,
        "light_roof": True,
        # after the first test match: the ground row of the back column is taken by the starting
        # store/battery (CS_OCCUPIED), turbines on the 55-wide cell block their neighbours and the laser
        "use_eco_slots": True,
        "eco_no_ground": True,
        "turbine_min_w": 90,
        # turbines stand on the tower roof (y=-295), nothing rests on them: the game tests the wind with rays
        # up to 600 to both sides (+-10 degrees), so any lower turbine has the solid tower in its wind on the
        # right (rules.wind_rays: 0% clear on the back block's roof at y=205); the turbine gallery / split
        # sandbag cell options (turbine_floor_y, split_cell) are not used here
        "turbine_roof_max_y": -295,
        # mortars take their top cells before the turbines take the roofs (both want the tower top)
        "reserve_mortar": True,
        # woodspam in front of the weapon column (door wall x=-2945), two layers 40 apart
        "woodspam": {"wall_x": -2945, "layers": [-2905, -2865], "rows": [-295, -195, -95],
                     "base": [(-2845, 5), (-2845, 5)]},
        "turbine_cheap_first": True,
        # lines of fire (rules.py): struts in front of weapons become background bracing in the plan,
        # mortars only where their arc is open (test matches: blocked cannon/snipers, mortar beside the tower)
        "clear_fire_lines": True,
        "mortar_open_arc": True,
        # one turbine per roof cell (test match: two side by side, 46-54 apart, failed with CS_OCCUPIED)
        "eco_orig": False,             # no battery/storage in cells of the starting fort
        # the starting fort's machine gun stands on the strut (-2996,504)-(-2895,505) of its lower front, beside the
        # workshop slot (test match 25.10.2026: the own devices listed by a failed sale, machinegun@64-65 at
        # 2949,503 for the mirrored team 2); not on the prow's roof strut, as assumed before
        "orig_devices": [((-2996.23, 503.57), (-2895.38, 505.41), "machinegun")],
        "weapon_min_w": 95,            # no weapons in narrow cells (<95 wide)
        "mortar_avoid_roof": True,
        "turbine_narrow_first": True,
        "tech_spill": True,
        # large weapons in the weapon column, in the two storeys below the top one: the floor of the top
        # storey rests on the weapon cell below, whose diagonals are background bracing (lines of fire),
        # and sagged 24-38 (test match: 20mm cannon there CS_UNSTABLE, the one a storey lower was placed)
        "aa_y": 250, "large_y": -195, "large_top_min": -195, "large_top_max": -95, "reserve_large": True, "crossbrace_large": True, "large_t": 0.2,
        # a heavy weapon's body sits 18 forward of its LinkT point (SelectionOffset, mirrored for team 1):
        # at 0.2 in the 155-wide cell and 0.32 in a 100-wide cell it stays inside its own cell, so the cell
        # behind it (marked "<weapon>+") keeps solid diagonals and a solid post (large_rear_solid)
        "large_t_narrow": (150, 0.32), "large_rear_solid": True,
        "snap": 45,
        "ground_snap": 25,
        # proven slots from Template-1/-2: (node A, node B, LinkT)
        "tech_slots": {
            "workshop": [((-3096, 503), (-2996, 504), 0.05), ((-3200, 503), (-3096, 503), 0.96),
                         ((-3300, 601), (-3199, 601), 0.99)],   # last one from weapon_pack's ToGWM2
            "upgrade": [((-3200, 600), (-3098, 602), 0.02)],
            "factory": [((-3200, 600), (-3098, 602), 0.04)],
            # from weapon_pack's own plan ToGWM2 (shifted into this frame by +3950/+3300)
            "munitions": [((-3400, 602), (-3299, 604), 0.49)],
        },
        # weapon_pack is always installed: cannons and 20mm cannons need the munitions plant
        "prereq": {"cannon": "munitions", "cannon20mm": "munitions", "munitions": "workshop"},
        "eco_slots": [((-3200, 403), (-3094, 407), 0.48), ((-3300, 510), (-3199, 509), 0.46)],
        "mines": [
            {"ground": (-3029.41, 700.0)},
            {"ground": (-3412.21, 700.0)},
            {"ground": (-3539.81, 700.0)},
        ],
        "header": "FortTeam = 1; FortId = 1; FortPos = { x = -2900.000000, y = 700.000000 }; ",
        "variants": "VANILLA_VARIANTS",
    },
}

# Workshop map "2v6 Vanilla (clean)" (2927068191): eight copies of the Vanilla starting fort (2 left, 6 right on a
# staircase, each step 900 back and 1000 higher, .dev/docs/maps/2v6-vanilla.md). Same starting fort and base plan as
# Vanilla; the terrain is the map's own around all eight forts laid over each other in the plan frame (each fort's
# anchor = the plan frame's (-3200, 700), team 2 mirrored): a plan must fit every spot. Behind the rock edge a cliff wall
# 0-200 back up to y -300 (the next fort stands on it); behind T2-4 (5900, -1900) the rock starts at y 600 already, where
# a back node (-3600, 602) was refused with CS_OBSTRUCTION and stalled that fort for 8 minutes (match 30.10.2026, when
# only T2-3's terrain was checked). fwe_dir is relative to data/; the map lives in the Workshop folder.
MAPS["Vanilla2v6"] = dict(MAPS["Vanilla"], **{
    "spr_map": "Vanilla",       # the starting fort (its .spr) of the plans' frame
    "fwe_dir": "../../../workshop/content/410900/2927068191",
    "fwe": "2v6 Vanilla clean.fwe",
    # world -> plan frame per fort: x' = -3200 -+ (x - anchor x), y' = 700 + (y - anchor y)
    "fwe_frame": {"plan_anchor": (-3200, 700),
                  "anchors": [((3200, 1100), True), ((4100, 100), True), ((5000, -900), True), ((5900, -1900), True),
                              ((6800, -3000), True), ((7700, -4000), True), ((-4100, -300), False),
                              ((-5100, -1600), False)]},
    # the next fort up stands on rock at y -300, all of it behind x -3592; its lowest storey (y -300..-398 here) never
    # holds a weapon, its starting machine gun fires at y ~-535 (the player, 30.10.2026): no node above -400, no device
    # box above -450 (first -250 / -300, below the next fort's rock)
    "ceiling": {"nodes": -400, "devices": -450},
    # degrees down and up a direct weapon must be able to aim on this staircase (.dev/docs/maps/2v6-vanilla.md); rules.check_plan warns
    "aim": (18, 18),
    # nodes (not foundations) at least this far from the rock of every spot (the game refused one 2 from it)
    "rock_clear": 15,
    # the next fort up, in this fort's plan frame: shifted 900 back and 1000 up (shift), any plan on any spot. The game
    # refuses a node within reach of another team's nodes (CS_NOTOWNED): mine-row nodes 92-138 from the lower fort's top
    # nodes were refused in three matches (30.10.2026), 172 and more were built. main() checks every pair of plans, nodes
    # at least clear apart
    "neighbour": {"shift": (-900, -1000), "clear": 160},
    "variants": "VANILLA2V6_VARIANTS",
})

# ----------------------------------------------------------------------------- Variants (archetypes)
# shape(x0, y0, x1, y1) -> True if the cell with these corners should be built

# A second anchor for the starting fort's top on the cliff: a foundation on the rock ledge at (-2230, -154) (its edge
# takes foundations), braced to the starting fort's node 307 (-2096, -94), before the first plan step. Its anchor
# 307-311 to the wall foundation (-2150, -185) carried the spine tower alone and was the most loaded strut of
# Abyss-2/-3/-5 (physics.py 0.76 / 0.53 / 0.63; with this strut 307-311 0.58 on Abyss-2 and max stress 0.69 / 0.45 /
# 0.51). The same idea as Vanilla's footing (_V_FOOTING).
_A_FOOTING = [((-2095.53, -94.38), (-2230, -154), "bracing")]

VARIANTS = {
    # Abyss-2, mortar battery (rebuilt 27.10.2026; the old Abyss-2, mortars on the open roofs of a wide tower, lost all
    # three test matches). The game's own Abyss-1 puts its three mortars on a storey over the starting fort's front
    # roof (y 5..-95, x -2000..-1700); here that storey is a hidden nest like Vanilla-2's (background bracing: the
    # player cannot see in, the shells pass out), 130 high, two mortars on its floor (the starting fort's roof struts,
    # 95 apart) behind a split front cell with two stacked sandbags and two layers of solid woodspam (the mortars lob
    # over them). Everything else hangs on the cliff: a one-cell spine tower against the wall (x -2100..-2000, from
    # the starting fort's top node at -250 up to the ledge) carries the ledge roof with the three ledge mines under it
    # and the turbines on it (the rock blocks their wind from the left, as for the game's Abyss-1); the third mortar
    # on the tower's top roof (nothing above it). Every cell X-braced (a cell with a device has background diagonals,
    # as stiff as solid ones); the machine guns (anti-air, later miniguns) in the tower's front cells behind doors,
    # the starting fort's own machine gun upgraded too.
    # After test 1 (27.10.2026, lost at 8.8 min, .dev/docs/history/abyss-2.md): an early sniper in the tower's first cell,
    # sold by the AI once it finds nothing to hit (FortRetire); the upgrade centre's cell under the starting fort
    # enclosed and shielded (it hung on a bare strut, open to snipers); two layers of wood in front of the starting
    # fort's lower front face, the reactor's wall (the player's rockets broke it and the reactor fell); a turbine
    # after each ledge mine (energy fell to ~300 with the turbines after all three mines).
    # Late game (after test 2, 27.10.2026: won, but the plan was done at ~480 s and the AI then sat at its storage
    # caps, 900 metal / 7000 energy): the sniper upgraded to an AP sniper, then the munitions plant and one 20mm
    # cannon (direct fire the player's flak cannot stop; lighter and lower than a cannon). Every direct-fire weapon
    # behind a short door cut to its shot, built with its cell before the weapon (split_doors).
    # After test 3 (27.10.2026, lost at 14.6 min): the sniper (tower foot, short door braced through its spot) was
    # refused with CS_UNSTABLE, and the spine tower leaned 40-170 toward the abyss, so the munitions plant on the
    # ledge roof, a machine gun and a mortar were refused up there. Following the player's fort of that match: a
    # lower block under the starting fort along the wall (x -2100..-1700, y 405..730, anchored to the wall's
    # foundations) carries the sniper (top storey, firing through two lane cells), the munitions plant (wall column,
    # its box kept clear, clear_boxes) and the 20mm (bottom storey at the wall, three lane cells); the tower is tied to
    # the cliff at every storey (the player's anchor points on the rock).
    "artillerie": {
        "title": "Mortar battery: hidden mortar nest over the starting fort behind sandbags, spine tower on the cliff, miniguns",
        "shape": lambda x0, y0, x1, y1: (
            (y0 >= -125 and y1 <= 5 and x0 >= -2000 and x1 <= -1700) or       # mortar nest
            (y0 >= -846 and y1 <= -250 and x0 >= -2100 and x1 <= -2000) or     # spine tower on the cliff wall
            (y0 >= -846 and y1 <= -746 and x0 >= -2500 and x1 <= -2100) or     # ledge roof (mines, turbines)
            (y0 >= 305 and y1 <= 405 and x0 >= -2000 and x1 <= -1900) or       # upgrade centre's cell
            (y0 >= 405 and y1 <= 750 and x0 >= -2100 and x1 <= -1700)),        # lower block under the starting fort
        # the early sniper is sold after 90 s in which it declined to fire with energy to spare (ai.lua, RETIRE)
        "retire": {"sniper": 90, "sniper2": 90},
        # the upgrade centre on Abyss-1's factory slot (its own slot at y 5 is the nest floor, beside the first mortar)
        "tech_slots": {"upgrade": [((-2002, 405), (-1901, 405), 0.94)],
                       # the munitions plant (box 170 high) in the lower block's wall column, on the floor at y 600, as
                       # close to the wall as it fits; its box (x -2095..-2005, y 430..600) kept clear (clear_boxes).
                       # Its own slot at y 305 lies under the workshop's body; on the ledge roof (test 3) the leaning
                       # tower made it CS_UNSTABLE and it stood in the open
                       "munitions": [((-2100, 600), (-2000, 600), 0.5)]},
        "cfg": {
            # one more column, so the nest's front cell (x -1800..-1700) has a neighbour on the grid
            "cols": [-2500, -2400, -2300, -2200, -2100, -2000, -1900, -1800, -1700, -1600],
            # the nest 130 high (y 5..-125: two stacked sandbags need 2 x 51); its back post is the starting fort's
            # node at (-1997, -96), onto which the grid point (-2000, -125) snaps; the lower block: storeys 405..550
            # (the sniper's: with its strut higher its box would reach the upgrade centre's body above), 550..600 and
            # 600..750 (the 20mm's; 150 is the longest post a new node may be built along); row 600 is the bottom
            # mine's chain node
            "rows": [-846, -746, -628, -502, -392, -250, -125, 5, 106, 206, 305, 405, 550, 600, 750],
            # the grid point (-2100, 550) snaps onto the starting fort's wall node (-2100, 500), 50 above it (test 5:
            # built as its own node straight down from (-2100, 400), its strut ran through that node, CS_OBSTRUCTION,
            # and the AI stood there for over three minutes)
            "snap": 50,
            "weapon_pick_best": True,
            "bottom_up": True,
            "crossbrace_y": -1000,
            # one diagonal per cell (two triangles; physics.py 29.10.2026: Abyss-2/-3/-5 13-14 % less wood, ~20
            # actions fewer, max stress equal or lower under both spring laws), the ledge anchor first
            "single_diagonal": True, "footing": _A_FOOTING,
            # weapons aiming upward right behind short doors on the upper side (test 4: the doors were cut for a level
            # shot from weapons 230-330 behind them; the targeting ray rose 4-7 degrees and hit the armour above the
            # door, the 20mm never fired). Like the player's 20mm (a strut rising 3.9 degrees, the weapon at its front
            # end) and shotgun: each weapon on its own strut rising 5 degrees from the post at x -1900 (45 above the
            # floor: at 37.5, the shortest strut, physics.py had the sagged piece refused) to the front post at x -1700,
            # where it ends at the bottom of the
            # door. The front post: door from the top down to that node, armour below; both ends of the weapon's
            # strut braced down-back below it (nothing through the weapon's box). The weapons at LinkT 0.425, their
            # muzzles ~15 behind the door (BARREL_LEN 100); the two cells (x -1900..-1700) are lanes
            "split_edges": [
                {"a": (-1900, 405), "b": (-1900, 550), "mid": (-1900, 505), "braces": [((-2000, 550), "bracing")]},
                {"a": (-1700, 405), "b": (-1700, 550), "mid": (-1700, 487.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 550), "bracing")]},
                {"a": (-1900, 600), "b": (-1900, 750), "mid": (-1900, 705), "braces": [((-2000, 750), "bracing")]},
                {"a": (-1700, 600), "b": (-1700, 750), "mid": (-1700, 687.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 750), "bracing")]}],
            # the two cannons on the cliff (the plan's cliff steps): each on its own strut falling 10 degrees (the
            # player's rockets there: 12-13) from a node off the rock, tied to two anchors on it, to a front node; the
            # cannon's body (half-width 95, 18 forward) ends 7 behind its door, LinkT = (strut length - 120) / length
            "weapon_struts": [((-1900, 505), (-1700, 487.5), 0.425, "sniper"),
                              ((-1900, 705), (-1700, 687.5), 0.425, "cannon20mm"),
                              ((-2140, -1040), (-1940, -1004.7), 0.41, "cannon"),
                              ((-2112, -1167), (-1917.4, -1132.72), 0.39, "cannon")],
            "lane_cells": [(-1900, 550), (-1800, 550), (-1900, 750), (-1800, 750)],
            # the boxes of the munitions plant and the weapons kept free of solid struts (devices stand in front of
            # background bracing): the posts at x -1800 they stand over, the storey tops their boxes reach into
            "clear_boxes": ["munitions", "sniper", "sniper2", "cannon20mm", "cannon"], "clear_boxes_tilted": True,
            "hidden_box": (-2000, -1700, -125, 5),
            # one device per strut: each mortar on its own roof strut of the starting fort, 95 apart (Abyss-1: 91-96)
            "mortar_slots": [((-2000, 5), (-1900, 5), 0.5), ((-1900, 5), (-1800, 5), 0.45)],
            "split_cell": [(-1800, -125)],
            "sandbag_slots": [(0, "floor", 0.5), (0, "mid", 0.5)],
            # machine guns in the tower's front cells, from the middle storey (their doors look out over the nest)
            "aa_y": -502,
            # the starting fort's machine gun (LinkT from the map's .spr), upgraded to a minigun like the planned ones
            "orig_devices": [((-1895, 110), (-1795, 114), "machinegun", 0.35)],
            # batteries and stores inside the starting fort (Abyss-1's slots), behind its armour; not the two slots at
            # y 500 (the munitions plant's box, the sniper's strut)
            "use_eco_slots": True,
            "eco_slots": [((-2100, 200), (-1998, 206), 0.51), ((-2100, 400), (-2002, 405), 0.46),
                          ((-1998, 206), (-1898, 210), 0.52)],
            "mortar_open_arc": True,
            "clear_fire_lines": True,
            # two solid layers in front of the nest's front post (x -1700): they shield the mortars and sandbags
            # from flat fire; the mortars lob over them
            # each layer braced down to the starting fort's front node (-1747, 110), like the nest's front node
            # (no woodspam in front of the upgrade centre's cell: the device is 180 wide on a 100-wide cell, its box
            # reaches 90 beyond the cell's front post, and a layer there would be built through it, rules.py warns)
            "woodspam": {"wall_x": -1700, "layers": [-1660, -1620], "rows": [-125, 5],
                         "base": [(-1747.27, 110.37), (-1747.27, 110.37)]},
            # nothing on the nest's roof: the grid would add a connecting cell there (x -2000..-1900, y -250..-125,
            # it touches the starting fort's node (-1997, -96)), in the first mortar's arc and resting on the
            # background bracing of the nest
            # ... and no connecting cell under the starting fort's lower front face (x -1800..-1700, y 305..405): its
            # floor would run from the starting fort's node (-1802, 318) through its node (-1751, 310)
            "keepout": [(-2000, -1900, -250, -125), (-1800, -1700, 305, 405)],
        },
        "plan": [
            # mortar rush: the workshop (on the starting fort, no structure, 60 s) sets the pace; meanwhile the bottom
            # mine (three struts), the nest with its sandbags (0 metal) and the sniper; the mortars as soon as the
            # workshop is finished, after their sandbags (placed first, Vanilla-2's mortars were destroyed 3-5 s later)
            ("tech", ["workshop"]),
            ("eco", ["mine"]),
            # the tower's first cell, its foot (-2000, -250) braced at once to the starting fort's nodes below it
            # (-2049, -197) and (-1997, -96); otherwise it hangs on the wall node (-2120, -250) alone
            ("build", [(-2100, -250)]),
            ("struts", [((-2000, -250), (-2049.41, -196.45), "bracing"), ((-2000, -250), (-1997.10, -95.84), "bracing")]),
            # the nest from the back to the front, then the front cell's floor node (beyond the starting fort's roof)
            # braced down to the starting fort's front node (-1747, 110), a triangle with the roof's front node
            # (-1797, 9), before its sandbags: built first, the front cell hung on that one roof node and swung down
            # (physics.py, sag ~320)
            ("build", [(-2000, 5), (-1900, 5), (-1800, 5)]),
            ("struts", [((-1700, 5), (-1747.27, 110.37), "bracing")]),
            ("defence", ["sandbags", "sandbags"]),
            ("weapons", ["mortar", "mortar"]),
            # the tower tied to the cliff storey by storey (the player's anchor points of test 3, on the rock): each
            # back node to a foundation on the wall, and each foundation to the node of the next storey (triangles);
            # alone, the one-cell tower leaned 40-170 toward the abyss in test 3. With the tower, before its mines: built
            # after the tower stood, the anchors took its sag as their rest length and physics.py put the starting
            # fort's back diagonal 307-311 at 0.82 instead of 0.76; they cost ~7 actions (test 6's late ledge mines
            # came from the sniper's storey, now after them)
            ("struts", [((-2100, -392), (-2162.70, -386.08), "bracing"), ((-2120.45, -250), (-2162.70, -386.08), "bracing")]),
            ("build", [(-2100, -392)]),
            ("struts", [((-2100, -502), (-2178.13, -527.18), "bracing"), ((-2162.70, -386.08), (-2100, -502), "bracing")]),
            ("build", [(-2100, -502)]),
            ("struts", [((-2100, -628), (-2180.78, -672.55), "bracing"), ((-2178.13, -527.18), (-2100, -628), "bracing")]),
            ("build", [(-2100, -628)]),
            ("struts", [((-2180.78, -672.55), (-2100, -746), "bracing")]),
            # then metal (the AI averaged 100-260 metal on Abyss against the player's ~510) and energy (a mortar shot
            # costs 200): the tower up to the ledge, a turbine on the ledge roof after each of its mines
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            # the lower block's top storey with the sniper's cell and its two lanes (short door at x -1700), then the
            # sniper (no tech), after the economy (test 6)
            ("build", [(-2100, 550), (-2000, 550), (-1900, 550), (-1800, 550)]),
            ("struts", [((-1900, 505), (-1700, 487.5), "bracing")]),
            ("weapons", ["sniper"]),
            # the corner under the starting fort's lower front face closed (test 6: the player's rockets broke in there,
            # under the reactor; the grid's cell there would have run through the starting fort's node (-1751, 310)):
            # from that node up to the lower block's top front nodes, and the starting fort's front node (-1695, 223)
            # down to (-1700, 405) as the front post (armour, it runs 54 clear of that node)
            ("struts", [((-1751.69, 314.55), (-1700, 405), "bracing"), ((-1751.69, 314.55), (-1800, 405), "bracing"),
                        ((-1694.52, 223.44), (-1700, 405), "armour")]),
            ("defence", ["woodspam"]),
            # two layers of wood in front of the starting fort's lower front face (nodes (-1746, 112), (-1695, 223),
            # (-1752, 315)), the reactor's wall: layer A at x ~-1655, layer B 40 further out, X-braced, hung from the
            # nest's woodspam above (those two posts background bracing: the starting fort's machine gun fires flat
            # through that band)
            ("struts", [((-1746.18, 112.27), (-1655, 112), "bracing"), ((-1694.52, 223.44), (-1650, 223), "bracing"),
                        ((-1751.69, 314.55), (-1655, 315), "bracing"),
                        ((-1655, 112), (-1650, 223), "bracing"), ((-1650, 223), (-1655, 315), "bracing"),
                        ((-1746.18, 112.27), (-1650, 223), "bracing"), ((-1694.52, 223.44), (-1655, 112), "bracing"),
                        ((-1694.52, 223.44), (-1655, 315), "bracing"), ((-1751.69, 314.55), (-1650, 223), "bracing"),
                        ((-1660, 5), (-1655, 112), "backbracing"),
                        ((-1655, 112), (-1615, 112), "bracing"), ((-1650, 223), (-1610, 223), "bracing"),
                        ((-1655, 315), (-1615, 315), "bracing"),
                        ((-1615, 112), (-1610, 223), "bracing"), ((-1610, 223), (-1615, 315), "bracing"),
                        ((-1655, 112), (-1610, 223), "bracing"), ((-1650, 223), (-1615, 112), "bracing"),
                        ((-1650, 223), (-1615, 315), "bracing"), ((-1610, 223), (-1655, 315), "bracing"),
                        ((-1620, 5), (-1615, 112), "backbracing")]),
            # ... and on down in front of the closed corner (y 315..405), to the lower block's top front node. Not further: in
            # front of the sniper's door it would have to be background bracing, which stops no shots (physics.py: the
            # extra weight at the front raised the starting fort's back diagonal 307-311 to 0.86)
            ("struts", [((-1655, 315), (-1655, 405), "bracing"), ((-1615, 315), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 405), "bracing"), ((-1655, 405), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 315), "bracing"), ((-1655, 315), (-1615, 405), "bracing"),
                        ((-1615, 315), (-1655, 405), "bracing")]),
            ("aa", ["machinegun"]),
            # the upgrade centre, then what needs no tech while it builds (60 s)
            # the upgrade centre on Abyss-1's factory slot, enclosed under the starting fort: its cell and the cell in
            # front of it (x -1900..-1800, where its 180-wide body reaches), with the armour front post at x -1800,
            # built right after it (background diagonals behind the device; in test 1 it hung on a bare strut, open
            # to snipers)
            ("tech", ["upgrade"]),
            ("build", [(-1900, 405)]),
            ("eco", ["battery", "store"]),
            ("aa", ["machinegun"]),
            ("upgrades", ["mortar2", "mortar2"]),
            ("upgrades", ["minigun", "minigun", "minigun"]),
            ("eco", ["turbine", "turbine"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2", "turbine2"]),
            ("eco", ["battery"]),
            ("upgrades", ["mine2", "mine2"]),
            # late game: the AP sniper, the lower block's lower storeys (the munitions plant's floor at y 600), the
            # munitions plant (800 m / 5000 e, 90 s), a store while it builds, the 20mm with its lanes
            ("upgrades", ["sniper2"]),
            ("build", [(-2100, 600), (-2000, 600), (-1900, 600), (-1800, 600)]),
            # the bottom storey (the wall cell last: its foundation (-2104, 750) is 150.4 below the node above it, so it
            # is built sideways from the cell beside it), the 20mm's strut
            ("build", [(-1800, 750), (-1900, 750), (-2000, 750), (-2100, 750)]),
            ("struts", [((-1900, 705), (-1700, 687.5), "bracing")]),
            ("tech", ["munitions"]),
            ("eco", ["store"]),
            ("weapons", ["cannon20mm"]),
            # two cannons on the cliff above the ledge mines, like the player's three rockets there (test 5): no
            # storeys, only what holds them. From the tower's top one cell of background bracing (y -846..-950: the
            # turbines' only wind passes there), then per cannon a strut falling 10 degrees from a node off the rock
            # (each tied to two anchors on the upper cliff face, x ~-2146..-2183) to a front node; the door in front of
            # each cannon square to its strut (130 long, like the player's slanted doors: an upright post crossed the
            # front top corner of the tilted box), the next cannon's strut on top of it (the box is 121 high). The
            # third mortar on the tower's top went: these struts stood in its arc
            ("struts", [((-2100, -846), (-2100, -950), "backbracing"), ((-2000, -846), (-2000, -950), "backbracing"),
                        ((-2100, -950), (-2000, -950), "backbracing"), ((-2100, -846), (-2000, -950), "backbracing"),
                        ((-2000, -846), (-2100, -950), "backbracing"),
                        ((-2100, -950), (-2182.73, -1050.25), "backbracing"), ((-2100, -950), (-2140, -1040), "bracing"),
                        ((-2182.73, -1050.25), (-2140, -1040), "bracing"), ((-2140, -1040), (-2162.18, -1110.06), "bracing"),
                        ((-2000, -950), (-1940, -1004.7), "backbracing"), ((-2100, -950), (-1940, -1004.7), "backbracing"),
                        ((-2140, -1040), (-1940, -1004.7), "bracing")]),
            ("struts", [((-1940, -1004.7), (-1917.4, -1132.72), "door"), ((-2140, -1040), (-2112, -1167), "bracing"),
                        ((-2162.18, -1110.06), (-2112, -1167), "bracing"), ((-2112, -1167), (-2148.94, -1210.1), "bracing"),
                        ((-2112, -1167), (-1917.4, -1132.72), "bracing")]),
            ("struts", [((-1917.4, -1132.72), (-1894.81, -1260.74), "door"), ((-2112, -1167), (-2095, -1297), "bracing"),
                        ((-2095, -1297), (-2146.48, -1249.93), "bracing"), ((-2095, -1297), (-2158.66, -1329.9), "bracing"),
                        ((-2095, -1297), (-1894.81, -1260.74), "bracing")]),
            ("weapons", ["cannon", "cannon"]),
        ],
    },
    # Abyss-3, firebeam rush (27.10.2026; replaces the sniper fortress, won 1/1 against a player who barely fired).
    # The factory line instead of Abyss-2's mortars: two firebeams as soon as the factory is finished, fired together at
    # one spot (ai.lua, Fire.Volley: two beams cut what one only burns), the laser late as the end game. Built on
    # Abyss-2 as it stands after its seventh test (.dev/docs/maps/abyss.md, .dev/docs/history/abyss-2.md):
    # - economy first (test 6: the sniper's storey before the ledge mines made them late): the workshop, the tower with
    #   its cliff anchors storey by storey (alone it leaned 40-170 in test 3), the three ledge mines with a turbine
    #   after each, then the factory and, while it builds, the sniper's storey and the sniper;
    # - the corner under the reactor's face closed (test 6: the player's rockets broke in there), the wood curtain in
    #   front of the face down to y 405;
    # - weapons on their own struts sloping toward the enemy right behind a door on their upper side (test 4: doors cut
    #   for a level shot left the targeting ray on the armour above them): below the reactor the sniper and firebeam 1
    #   in the lower block under the starting fort (Abyss-2's sniper and 20mm, which fired 54 times in test 7); above
    #   the reactor firebeam 2 and the laser on Abyss-2's two cliff perches over the ledge mines (struts falling 10
    #   degrees behind slanted doors; Abyss-2's cannons were placed there in test 7; the tower-top column went);
    # - snap 50 and no cell under the starting fort's lower front face (test 5: a strut through the wall node
    #   (-2100, 500) stalled the AI for three minutes).
    # No mortar nest. Factory on Abyss-1's slot (y 405, enclosed, like Abyss-2's upgrade centre); the upgrade centre on
    # its own slot inside the starting fort's top storey. Energy is what a beam costs (firebeam 1500, laser 5000; the
    # factory 5000, the laser 6000 to place): a battery before the factory, three before the laser.
    "firebeam": {
        "title": "Firebeam rush: two firebeams firing together below and above the reactor, early sniper, laser as the end game",
        "shape": lambda x0, y0, x1, y1: (
            (y0 >= -846 and y1 <= -250 and x0 >= -2100 and x1 <= -2000) or     # spine tower on the cliff wall
            (y0 >= -846 and y1 <= -746 and x0 >= -2500 and x1 <= -2100) or     # ledge roof (mines, turbines)
            (y0 >= 305 and y1 <= 405 and x0 >= -2000 and x1 <= -1900) or       # factory's cell
            (y0 >= 405 and y1 <= 750 and x0 >= -2100 and x1 <= -1700)),        # lower block under the starting fort
        # the early sniper is sold after 90 s in which it declined to fire with energy to spare (ai.lua, RETIRE)
        "retire": {"sniper": 90},
        "cfg": {
            "cols": [-2500, -2400, -2300, -2200, -2100, -2000, -1900, -1800, -1700, -1600],
            # Abyss-2's rows: the lower block's storeys 405..550 (the sniper's), 550..600 and 600..750 (firebeam 1's)
            "rows": [-846, -746, -628, -502, -392, -250, -125, 5, 106, 206, 305, 405, 550, 600, 750],
            # the grid point (-2100, 550) snaps onto the starting fort's wall node (-2100, 500) (Abyss-2, test 5)
            "snap": 50,
            "weapon_pick_best": True,
            "bottom_up": True,
            "crossbrace_y": -1000,
            # one diagonal per cell (two triangles; physics.py 29.10.2026: Abyss-2/-3/-5 13-14 % less wood, ~20
            # actions fewer, max stress equal or lower under both spring laws), the ledge anchor first
            "single_diagonal": True, "footing": _A_FOOTING,
            # the lower weapons' doors as on Abyss-2: each front post split where the weapon's strut ends, door above
            # (from the storey top down to that node), armour below; both ends of the strut braced down-back below it
            "split_edges": [
                {"a": (-1900, 405), "b": (-1900, 550), "mid": (-1900, 505), "braces": [((-2000, 550), "bracing")]},
                {"a": (-1700, 405), "b": (-1700, 550), "mid": (-1700, 487.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 550), "bracing")]},
                {"a": (-1900, 600), "b": (-1900, 750), "mid": (-1900, 705), "braces": [((-2000, 750), "bracing")]},
                {"a": (-1700, 600), "b": (-1700, 750), "mid": (-1700, 687.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 750), "bracing")]}],
            # the sniper at Abyss-2's LinkT (0.425, muzzle ~16 behind its door). Firebeam and laser have a 58-long barrel
            # (the 20mm's and the sniper's 100) and a centred body (half-width 50): the muzzle ~16 behind the door at
            # LinkT = (strut length - 74) / length, 0.63 on the lower block's strut and the upper perch, 0.64 on the lower
            # perch; their bodies end 24 behind the door (Abyss-2's cannons there: 7)
            "weapon_struts": [((-1900, 505), (-1700, 487.5), 0.425, "sniper"),
                              ((-1900, 705), (-1700, 687.5), 0.63, "firebeam"),
                              ((-2140, -1040), (-1940, -1004.7), 0.64, "firebeam"),
                              ((-2112, -1167), (-1917.4, -1132.72), 0.63, "laser")],
            "lane_cells": [(-1900, 550), (-1800, 550), (-1900, 750), (-1800, 750)],
            # the weapons' boxes kept free of solid struts (the posts at x -1800 they stand over, the storey tops),
            # on the perches tilted with their struts
            "clear_boxes": ["sniper", "firebeam", "laser"], "clear_boxes_tilted": True,
            # machine guns (anti-air, later miniguns) in the tower's front cells; the starting fort's machine gun is
            # upgraded too
            "aa_y": -502,
            "orig_devices": [((-1895, 110), (-1795, 114), "machinegun", 0.35)],
            # batteries and stores inside the starting fort (Abyss-2's slots: not the two at y 500, the sniper's strut),
            # then the lower block's bottom wall cell and the ledge cell beside the tower's top (behind the tower). Chosen
            # freely, a battery stood beside firebeam 1 with the brace under its strut through its box; the wall cell
            # of the sniper's storey has a sloping floor (the grid point (-2100, 550) snaps onto (-2100, 500))
            "use_eco_slots": True,
            "eco_slots": [((-2100, 200), (-1998, 206), 0.51), ((-2100, 400), (-2002, 405), 0.46),
                          ((-1998, 206), (-1898, 210), 0.52),
                          ((-2104.43, 750.32), (-2000, 750), 0.5), ((-2200, -746), (-2100, -746), 0.5)],
            "clear_fire_lines": True,
            # no connecting cell under the starting fort's lower front face (its floor would run through the starting
            # fort's node (-1751, 310)); the corner is closed by explicit struts instead
            "keepout": [(-1800, -1700, 305, 405)],
        },
        "plan": [
            # the workshop (on the starting fort, no structure, 60 s) opens the factory; meanwhile the bottom mine, then
            # the lower block's top storey and the early sniper (no tech) before the tower, as Abyss-2 puts its mortars
            # first (test 1, 27.10.2026: the sniper after the factory, the AI's first shot came at ~300 s)
            ("tech", ["workshop"]),
            ("eco", ["mine"]),
            ("build", [(-2100, 550), (-2000, 550), (-1900, 550), (-1800, 550)]),
            ("struts", [((-1900, 505), (-1700, 487.5), "bracing")]),
            ("weapons", ["sniper"]),
            # the tower's first cell, its foot braced to the starting fort, then the tower tied to the cliff storey by
            # storey with its growth (Abyss-2's anchors; built after the tower stood, they took its sag as rest length)
            ("build", [(-2100, -250)]),
            ("struts", [((-2000, -250), (-2049.41, -196.45), "bracing"), ((-2000, -250), (-1997.10, -95.84), "bracing")]),
            ("struts", [((-2100, -392), (-2162.70, -386.08), "bracing"), ((-2120.45, -250), (-2162.70, -386.08), "bracing")]),
            ("build", [(-2100, -392)]),
            ("struts", [((-2100, -502), (-2178.13, -527.18), "bracing"), ((-2162.70, -386.08), (-2100, -502), "bracing")]),
            ("build", [(-2100, -502)]),
            ("struts", [((-2100, -628), (-2180.78, -672.55), "bracing"), ((-2178.13, -527.18), (-2100, -628), "bracing")]),
            ("build", [(-2100, -628)]),
            ("struts", [((-2180.78, -672.55), (-2100, -746), "bracing")]),
            # metal and energy first (test 6): the three ledge mines, a turbine after each
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            # the factory costs 800 metal and 5000 energy: a store (900 metal) and a battery (5000 energy) first
            ("eco", ["battery", "store"]),
            ("tech", ["factory"]),
            # the factory enclosed under the starting fort (its cell and the cell in front, where its 180-wide body
            # reaches; Abyss-2's upgrade centre on this slot hung on a bare strut and was sniped)
            ("build", [(-1900, 405)]),
            # while the factory builds (90 s): the corner under the starting fort's lower front face closed (Abyss-2's
            # struts: from its node (-1751, 315) up to the lower block's top front nodes, the armour front post from its
            # node (-1695, 223) down to (-1700, 405))
            ("struts", [((-1751.69, 314.55), (-1700, 405), "bracing"), ((-1751.69, 314.55), (-1800, 405), "bracing"),
                        ((-1694.52, 223.44), (-1700, 405), "armour")]),
            # firebeam 1's storeys at the bottom of the lower block (the wall cell last: its foundation (-2104, 750) is
            # 150.4 below the node above it, so it is built sideways), its strut
            ("build", [(-2100, 600), (-2000, 600), (-1900, 600), (-1800, 600)]),
            ("build", [(-1800, 750), (-1900, 750), (-2000, 750), (-2100, 750)]),
            ("struts", [((-1900, 705), (-1700, 687.5), "bracing")]),
            # firebeam 2's perch on the cliff above the ledge mines (Abyss-2's lower cannon perch): from the tower's top
            # one cell of background bracing (y -846..-950, the turbines' only wind passes there), the strut falling 10
            # degrees from a node off the rock, tied to two anchors on the upper cliff face, to a front node; its door
            # square to the strut, the laser's perch strut on top of it
            ("struts", [((-2100, -846), (-2100, -950), "backbracing"), ((-2000, -846), (-2000, -950), "backbracing"),
                        ((-2100, -950), (-2000, -950), "backbracing"), ((-2100, -846), (-2000, -950), "backbracing"),
                        ((-2000, -846), (-2100, -950), "backbracing"),
                        ((-2100, -950), (-2182.73, -1050.25), "backbracing"), ((-2100, -950), (-2140, -1040), "bracing"),
                        ((-2182.73, -1050.25), (-2140, -1040), "bracing"), ((-2140, -1040), (-2162.18, -1110.06), "bracing"),
                        ((-2000, -950), (-1940, -1004.7), "backbracing"), ((-2100, -950), (-1940, -1004.7), "backbracing"),
                        ((-2140, -1040), (-1940, -1004.7), "bracing")]),
            ("struts", [((-1940, -1004.7), (-1917.4, -1132.72), "door"), ((-2140, -1040), (-2112, -1167), "bracing"),
                        ((-2162.18, -1110.06), (-2112, -1167), "bracing"), ((-2112, -1167), (-2148.94, -1210.1), "bracing"),
                        ((-2112, -1167), (-1917.4, -1132.72), "bracing")]),
            # the perch hidden (test 1: the player saw both cliff weapons placed): its quadrilateral (weapon strut, door,
            # the strut above, the back edge) closed into four triangles of background bracing around a node in its back
            # part, clear of the firebeam's box (a diagonal across it would be 236-241 long, the game allows 218)
            ("struts", [((-2140, -1040), (-2090, -1100), "backbracing"), ((-2090, -1100), (-2112, -1167), "backbracing"),
                        ((-2090, -1100), (-1940, -1004.7), "backbracing"), ((-2090, -1100), (-1917.4, -1132.72), "backbracing")]),
            ("weapons", ["firebeam", "firebeam"]),
            # two layers of wood in front of the starting fort's lower front face (Abyss-2's reactor wall), braced to its
            # nodes (-1746, 112), (-1695, 223), (-1752, 315), and on down in front of the closed corner to y 405 (not
            # further: in front of the sniper's door it would have to be background bracing)
            ("struts", [((-1746.18, 112.27), (-1655, 112), "bracing"), ((-1694.52, 223.44), (-1650, 223), "bracing"),
                        ((-1751.69, 314.55), (-1655, 315), "bracing"),
                        ((-1655, 112), (-1650, 223), "bracing"), ((-1650, 223), (-1655, 315), "bracing"),
                        ((-1746.18, 112.27), (-1650, 223), "bracing"), ((-1694.52, 223.44), (-1655, 112), "bracing"),
                        ((-1694.52, 223.44), (-1655, 315), "bracing"), ((-1751.69, 314.55), (-1650, 223), "bracing"),
                        ((-1655, 112), (-1615, 112), "bracing"), ((-1650, 223), (-1610, 223), "bracing"),
                        ((-1655, 315), (-1615, 315), "bracing"),
                        ((-1615, 112), (-1610, 223), "bracing"), ((-1610, 223), (-1615, 315), "bracing"),
                        ((-1655, 112), (-1610, 223), "bracing"), ((-1650, 223), (-1615, 112), "bracing"),
                        ((-1650, 223), (-1615, 315), "bracing"), ((-1610, 223), (-1655, 315), "bracing")]),
            ("struts", [((-1655, 315), (-1655, 405), "bracing"), ((-1615, 315), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 405), "bracing"), ((-1655, 405), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 315), "bracing"), ((-1655, 315), (-1615, 405), "bracing"),
                        ((-1615, 315), (-1655, 405), "bracing")]),
            ("aa", ["machinegun"]),
            # the upgrade centre, then what needs no tech while it builds (60 s)
            ("tech", ["upgrade"]),
            ("eco", ["battery"]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2", "turbine2"]),
            ("upgrades", ["minigun", "minigun", "minigun"]),
            # end game: the laser (1000 metal, 6000 energy to place: a third battery) on Abyss-2's upper cannon perch,
            # its door square to the strut and the roof strut over it
            ("eco", ["battery"]),
            ("struts", [((-1917.4, -1132.72), (-1894.81, -1260.74), "door"), ((-2112, -1167), (-2095, -1297), "bracing"),
                        ((-2095, -1297), (-2146.48, -1249.93), "bracing"), ((-2095, -1297), (-2158.66, -1329.9), "bracing"),
                        ((-2095, -1297), (-1894.81, -1260.74), "bracing")]),
            # hidden like the firebeam's perch: four triangles of background bracing around a node in the back part
            ("struts", [((-2112, -1167), (-2070, -1225), "backbracing"), ((-2070, -1225), (-2095, -1297), "backbracing"),
                        ((-2070, -1225), (-1917.4, -1132.72), "backbracing"), ((-2070, -1225), (-1894.81, -1260.74), "backbracing")]),
            ("weapons", ["laser"]),
            ("upgrades", ["mine2", "mine2"]),
        ],
    },
    # Abyss-4 (heavy front, two cannons) dropped on 29.10.2026: never rebuilt like the others, 0 of 2 matches won, its
    # workshop and munitions plant overlap (rules.py) and physics.py let it sag 164 (falls with the strain law); the
    # placeholder keeps Abyss-5 at its number
    "schwer": None,
    # Abyss-5, rocket rush with smoke (rebuilt 28.10.2026; the old Abyss-5 on Abyss-4's shape, rockets in the two tall
    # front storeys and smoke launchers on open roofs in front of the shotguns, lost its only match 0/1: it stalled on the
    # ledge foundations before the armoury). Built on Abyss-2/-3 as they stand (.dev/docs/maps/abyss.md) and on Vanilla-5's
    # rocket tests (.dev/docs/maps/vanilla.md):
    # - one early weapon, then the economy (Abyss-2 test 6, Abyss-3 test 1): the armoury (400 m / 2000 e, 60 s, opens EMP
    #   rockets, smoke and flak; no workshop), the bottom mine, EMP rocket 1 at once, then the tower with its cliff
    #   anchors storey by storey and the three ledge mines with a turbine after each;
    # - the rockets on Abyss-2's sloping struts below the reactor (rising 5 degrees to the bottom of a door on their
    #   upper side; test 4: doors cut for a level shot left the ray on the armour above them): EMP rocket 1 in the lower
    #   block's top storey (Abyss-2's sniper spot), EMP rocket 2 in its bottom storey (Abyss-2's 20mm, 54 shots in test
    #   7); each in its own row with its lanes (a weapon blocks every weapon behind it in its row);
    # - the smoke launcher in a closed cell over the starting fort's front roof (the front cell of Abyss-2's nest) with a
    #   door roof and a door in front (Vanilla-5: on an open roof it was destroyed five times); no sandbags or woodspam in
    #   its row ahead of it: they block the line of fire (the player, 28.10.2026);
    # - the flak in the tower's lowest front cell (142 high, the flak's box is 118) behind a full door it opens (Vanilla-5:
    #   above a low shield it was sniped), out of every other weapon's row; one machine gun above it;
    # - the corner under the reactor closed and the wood curtain in front of the reactor's face (Abyss-2 test 6), snap
    #   50 and no cell under the starting fort's lower front face (test 5's stall);
    # - late game (Abyss-2 test 2: done at ~480 s, then idle at the caps): EMP rocket 3 on Abyss-2's lower cliff perch,
    #   hidden like Abyss-3's perches, upgraded to a rocket.
    "raketen": {
        "title": "Rocket rush: armoury, EMP rockets below the reactor on sloping struts behind short doors, smoke in the hidden nest, flak in the tower, a third rocket on the cliff",
        "shape": lambda x0, y0, x1, y1: (
            (y0 >= -125 and y1 <= 5 and x0 >= -1800 and x1 <= -1700) or       # smoke cell (front of Abyss-2's nest)
            (y0 >= -846 and y1 <= -250 and x0 >= -2100 and x1 <= -2000) or     # spine tower on the cliff wall
            (y0 >= -846 and y1 <= -746 and x0 >= -2500 and x1 <= -2100) or     # ledge roof (mines, turbines)
            (y0 >= 405 and y1 <= 750 and x0 >= -2100 and x1 <= -1700)),        # lower block under the starting fort
        # the armoury in the middle of its strut (no workshop here): at 0.3 its box (x -2115..-2025) stuck out 15
        # behind the starting fort's back post x -2100, where nothing closes a triangle
        "tech_slots": {"armoury": [((-2100, 300), (-2001, 305), 0.5)]},
        "cfg": {
            "cols": [-2500, -2400, -2300, -2200, -2100, -2000, -1900, -1800, -1700, -1600],
            # Abyss-2's rows: the nest 130 high (y 5..-125), the lower block's storeys 405..550 (rocket 1's), 550..600
            # and 600..750 (rocket 2's)
            "rows": [-846, -746, -628, -502, -392, -250, -125, 5, 106, 206, 305, 405, 550, 600, 750],
            # the grid point (-2100, 550) snaps onto the starting fort's wall node (-2100, 500) (Abyss-2, test 5)
            "snap": 50,
            "weapon_pick_best": True,
            "bottom_up": True,
            "crossbrace_y": -1000,
            # one diagonal per cell (two triangles; physics.py 29.10.2026: Abyss-2/-3/-5 13-14 % less wood, ~20
            # actions fewer, max stress equal or lower under both spring laws), the ledge anchor first
            "single_diagonal": True, "footing": _A_FOOTING,
            # the rockets' doors as on Abyss-2: each front post split where the weapon's strut ends, door above (from the
            # storey top down to that node, covering the barrel 65 above the strut), armour below; both ends of the
            # strut braced down-back below it
            "split_edges": [
                {"a": (-1900, 405), "b": (-1900, 550), "mid": (-1900, 505), "braces": [((-2000, 550), "bracing")]},
                {"a": (-1700, 405), "b": (-1700, 550), "mid": (-1700, 487.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 550), "bracing")]},
                {"a": (-1900, 600), "b": (-1900, 750), "mid": (-1900, 705), "braces": [((-2000, 750), "bracing")]},
                {"a": (-1700, 600), "b": (-1700, 750), "mid": (-1700, 687.5), "materials": {"a": "door", "b": "armour"},
                 "braces": [((-1800, 750), "bracing")]}],
            # a rocket's body is centred (half-width 40), its barrel 60 long: LinkT = (strut length - 76) / length puts
            # the muzzle ~16 behind the door, as for Abyss-2's weapons (0.62 on the lower block's struts, 0.63 on the
            # perch). The flak on the tower's lowest floor (the starting fort's wall node to the tower's foot)
            "weapon_struts": [((-1900, 505), (-1700, 487.5), 0.62, "rocketemp"),
                              ((-1900, 705), (-1700, 687.5), 0.62, "rocketemp"),
                              ((-2140, -1040), (-1940, -1004.7), 0.63, "rocketemp"),
                              ((-2120.45, -250), (-2000, -250), 0.5, "flak")],
            "lane_cells": [(-1900, 550), (-1800, 550), (-1900, 750), (-1800, 750)],
            # the rockets' boxes (112 high) reach over the posts at x -1800 and a little into the storey tops: those
            # struts become background bracing (devices stand in front of it); on the perch tilted with the strut. The
            # smoke launcher's cell diagonals likewise
            "clear_boxes": ["rocketemp", "rocket", "flak", "shotgun", "smokebomb"], "clear_boxes_tilted": True,
            # the smoke launcher in a closed cell over the starting fort's front roof (the front cell of Abyss-2's nest,
            # x -1800..-1700, y -125..5, 130 high; the launcher's box is ~127): a door roof (it lobs upward) and a door
            # front post, the AI opens both to fire; nothing solid ahead of it in its row (the player, 28.10.2026:
            # sandbags block the line of fire, a weapon in the open is found by its first shot). The only spot with open
            # sky above it: the tower's cells have more tower above, its top lies under the cliff perch
            "mortar_slots": [((-1800, 5), (-1700, 5), 0.5)],
            "mortar_open_arc": True,
            # the machine gun (anti-air, later a minigun) in the tower's front cell above the flak; the starting fort's
            # machine gun is upgraded too
            "aa_y": -502,
            "orig_devices": [((-1895, 110), (-1795, 114), "machinegun", 0.35)],
            # batteries and stores inside the starting fort (not the slot at y 200, under the armoury's box, nor those
            # at y 500, rocket 1's strut), the lower block's bottom wall cell and the ledge cell beside the tower's top
            "use_eco_slots": True,
            "eco_slots": [((-2100, 400), (-2002, 405), 0.46), ((-1998, 206), (-1898, 210), 0.52),
                          ((-2104.43, 750.32), (-2000, 750), 0.5), ((-2200, -746), (-2100, -746), 0.5)],
            "clear_fire_lines": True,
            # nothing on the nest's roof (a connecting cell there would stand in the smoke's arc), no cell under the
            # starting fort's lower front face (its floor would run through the starting fort's node (-1751, 310))
            "keepout": [(-2000, -1900, -250, -125), (-1800, -1700, 305, 405)],
        },
        "plan": [
            # the armoury (on weapon_pack's ToGA1 slot inside the starting fort, no structure) sets the pace; meanwhile
            # the bottom mine, rocket 1's storey and lanes, then EMP rocket 1 (the AI waits on it until the armoury is
            # finished): one early weapon before the tower (Abyss-3 test 1: no weapon before ~300 s)
            ("tech", ["armoury"]),
            ("eco", ["mine"]),
            ("build", [(-2100, 550), (-2000, 550), (-1900, 550), (-1800, 550)]),
            ("struts", [((-1900, 505), (-1700, 487.5), "bracing")]),
            ("weapons", ["rocketemp"]),
            # the tower's first cell, its foot braced to the starting fort, then the tower tied to the cliff storey by
            # storey with its growth (Abyss-2's anchors; alone it leaned 40-170 in test 3)
            ("build", [(-2100, -250)]),
            ("struts", [((-2000, -250), (-2049.41, -196.45), "bracing"), ((-2000, -250), (-1997.10, -95.84), "bracing")]),
            ("struts", [((-2100, -392), (-2162.70, -386.08), "bracing"), ((-2120.45, -250), (-2162.70, -386.08), "bracing")]),
            ("build", [(-2100, -392)]),
            ("struts", [((-2100, -502), (-2178.13, -527.18), "bracing"), ((-2162.70, -386.08), (-2100, -502), "bracing")]),
            ("build", [(-2100, -502)]),
            ("struts", [((-2100, -628), (-2180.78, -672.55), "bracing"), ((-2178.13, -527.18), (-2100, -628), "bracing")]),
            ("build", [(-2100, -628)]),
            ("struts", [((-2180.78, -672.55), (-2100, -746), "bracing")]),
            # metal and energy (the AI averaged 100-260 metal on Abyss; Vanilla-5's rockets starved of energy with the
            # first turbine late): the three ledge mines, a turbine after each, a battery
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("eco", ["battery"]),
            # the smoke cell, its floor node braced down to the starting fort's front node (Abyss-2: built without it,
            # the nest's front cell swung down, physics.py sag ~320), the door roof and door front post, then the smoke
            # launcher inside
            ("build", [(-1800, 5)]),
            ("struts", [((-1700, 5), (-1747.27, 110.37), "bracing"),
                        ((-1800, -125), (-1700, -125), "door"), ((-1700, -125), (-1700, 5), "door")]),
            ("weapons", ["smokebomb"]),
            # the corner under the starting fort's lower front face closed (Abyss-2 test 6: the player's rockets broke in
            # there): from its node (-1751, 315) up to the lower block's top front nodes, the armour front post from its
            # node (-1695, 223) down to (-1700, 405)
            ("struts", [((-1751.69, 314.55), (-1700, 405), "bracing"), ((-1751.69, 314.55), (-1800, 405), "bracing"),
                        ((-1694.52, 223.44), (-1700, 405), "armour")]),
            # rocket 2's storeys at the bottom of the lower block (the wall cell last: its foundation (-2104, 750) is
            # 150.4 below the node above it, so it is built sideways), its strut, EMP rocket 2
            ("build", [(-2100, 600), (-2000, 600), (-1900, 600), (-1800, 600)]),
            ("build", [(-1800, 750), (-1900, 750), (-2000, 750), (-2100, 750)]),
            ("struts", [((-1900, 705), (-1700, 687.5), "bracing")]),
            ("weapons", ["rocketemp"]),
            # the flak behind a full door in the tower's front post (Vanilla-5: the door it opens; above a 65-high
            # shield it was sniped)
            ("struts", [((-2000, -392), (-2000, -250), "door")]),
            ("aa", ["flak"]),
            # two layers of wood in front of the starting fort's lower front face (Abyss-2's reactor wall), braced to its
            # nodes (-1746, 112), (-1695, 223), (-1752, 315) (as on Abyss-3: no nest woodspam to hang it from), and on
            # down in front of the closed corner to y 405
            ("struts", [((-1746.18, 112.27), (-1655, 112), "bracing"), ((-1694.52, 223.44), (-1650, 223), "bracing"),
                        ((-1751.69, 314.55), (-1655, 315), "bracing"),
                        ((-1655, 112), (-1650, 223), "bracing"), ((-1650, 223), (-1655, 315), "bracing"),
                        ((-1746.18, 112.27), (-1650, 223), "bracing"), ((-1694.52, 223.44), (-1655, 112), "bracing"),
                        ((-1694.52, 223.44), (-1655, 315), "bracing"), ((-1751.69, 314.55), (-1650, 223), "bracing"),
                        ((-1655, 112), (-1615, 112), "bracing"), ((-1650, 223), (-1610, 223), "bracing"),
                        ((-1655, 315), (-1615, 315), "bracing"),
                        ((-1615, 112), (-1610, 223), "bracing"), ((-1610, 223), (-1615, 315), "bracing"),
                        ((-1655, 112), (-1610, 223), "bracing"), ((-1650, 223), (-1615, 112), "bracing"),
                        ((-1650, 223), (-1615, 315), "bracing"), ((-1610, 223), (-1655, 315), "bracing")]),
            ("struts", [((-1655, 315), (-1655, 405), "bracing"), ((-1615, 315), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 405), "bracing"), ((-1655, 405), (-1615, 405), "bracing"),
                        ((-1700, 405), (-1655, 315), "bracing"), ((-1655, 315), (-1615, 405), "bracing"),
                        ((-1615, 315), (-1655, 405), "bracing")]),
            ("aa", ["machinegun"]),
            # the upgrade centre (its own slot in the starting fort's top storey, under the nest), then what needs no
            # tech while it builds (60 s), then the rockets
            ("tech", ["upgrade"]),
            ("eco", ["store", "battery"]),
            ("upgrades", ["rocket", "rocket"]),
            ("eco", ["turbine"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2", "turbine2"]),
            ("upgrades", ["shotgun", "minigun", "minigun"]),
            # late game: EMP rocket 3 on Abyss-2's lower cliff perch above the ledge mines (its cannon was placed there in
            # test 7): from the tower's top one cell of background bracing (the turbines' only wind passes there), the
            # strut falling 10 degrees from a node off the rock, tied to two anchors on the upper cliff face, to a front
            # node; the door square to the strut, the roof strut over it; the perch closed into four triangles of
            # background bracing around a node in its back part, so the player does not see the rocket placed (Abyss-3
            # test 1)
            ("struts", [((-2100, -846), (-2100, -950), "backbracing"), ((-2000, -846), (-2000, -950), "backbracing"),
                        ((-2100, -950), (-2000, -950), "backbracing"), ((-2100, -846), (-2000, -950), "backbracing"),
                        ((-2000, -846), (-2100, -950), "backbracing"),
                        ((-2100, -950), (-2182.73, -1050.25), "backbracing"), ((-2100, -950), (-2140, -1040), "bracing"),
                        ((-2182.73, -1050.25), (-2140, -1040), "bracing"), ((-2140, -1040), (-2162.18, -1110.06), "bracing"),
                        ((-2000, -950), (-1940, -1004.7), "backbracing"), ((-2100, -950), (-1940, -1004.7), "backbracing"),
                        ((-2140, -1040), (-1940, -1004.7), "bracing")]),
            ("struts", [((-1940, -1004.7), (-1917.4, -1132.72), "door"), ((-2140, -1040), (-2112, -1167), "bracing"),
                        ((-2162.18, -1110.06), (-2112, -1167), "bracing"), ((-2112, -1167), (-2148.94, -1210.1), "bracing"),
                        ((-2112, -1167), (-1917.4, -1132.72), "bracing")]),
            ("struts", [((-2140, -1040), (-2090, -1100), "backbracing"), ((-2090, -1100), (-2112, -1167), "backbracing"),
                        ((-2090, -1100), (-1940, -1004.7), "backbracing"), ((-2090, -1100), (-1917.4, -1132.72), "backbracing")]),
            ("weapons", ["rocketemp"]),
            ("eco", ["battery"]),
            ("upgrades", ["rocket"]),
            ("upgrades", ["mine2", "mine2"]),
        ],
    },
}


def _box(x0, x1, y0, y1):
    return lambda a, b, c, d: a >= x0 and c <= x1 and b >= y0 and d <= y1


def _union(*fs):
    return lambda a, b, c, d: any(f(a, b, c, d) for f in fs)


# Vanilla: columns -3500 .. -2845, rows -395 .. 700. Reactor at (-3040, 305) (keep-out zone).
# The rock ends at x=-2900 and the starting fort leans forward, so the forts grow backwards
# (left column on new foundations) and upwards over the starting fort, never out over the cliff.
# Every variant starts with economy (3rd mine + turbines in the first seconds), as the guide advises.
_V_BACK = _box(-3600, -3100, 205, 700)       # back block down to the ground (counterweight, eco, tech)


def _v_terrace(*steps):
    """Storeys over the starting fort roof (y=205), each given as (top y, front x): the storeys step
    back, so every storey has its own front cell for a weapon and roof space behind it."""
    fs, y1 = [], 205
    for y0, x1 in steps:
        fs.append(_box(-3500, x1, y0, y1))
        y1 = y0
    return _union(*fs)


_V_STEPS = _v_terrace((5, -2845), (-95, -2845), (-195, -3100))
# weapon tower (x -3400..-2945, five storeys up to y=-295): solid and X-braced, standing on the back
# block and the starting fort's roof posts (-3093, -2945); weapon column at the front, mortars and the
# turbines on its roof (the only height where the wind reaches a turbine from both sides).
# The back block (x -3600..-3100) ends at the starting fort's roof. The prow (-2945..-2845, beyond the
# cliff edge at -2900) carries two light storeys.
_V_TALL = _union(_box(-3400, -2945, -295, 205), _box(-2945, -2845, 5, 205))
# sniper and mortar rush (Vanilla-2): the mortars cannot wait for a five-storey tower (~165 struts before its roof).
# Two storeys over the starting fort's roof and one column back (x -3500..-2845; rows of the variant: 205, 105, -25):
# the first one solid (the sniper on the starting fort's roof beam, like the game's Template-2, firing through the
# prow storey with the starting fort's machine gun; on the prow it was refused with CS_UNSTABLE in both test matches,
# 25.10.2026), the second one hidden behind background bracing: the mortar nest over the deck and the turbine gallery
# behind it, each behind two stacked sandbags (details in VANILLA_VARIANTS).
_V_RUSH_DECK = _union(_box(-3500, -2845, -25, 205), _V_BACK)
# heavy weapons placed like weapon_pack's own ToGWM2 (shifted into this frame: 20mm on a 100-wide cell at
# x -3303..-3203, LinkT 0.75; cannon a column back, LinkT 0.74): (left x, floor y, LinkT). They stand behind
# the 155-wide front cells and fire through them (fire lanes, mark_large). The second one stands directly
# above the first, in the front part of the tower: one column back (x -3300..-3200), a storey higher or lower,
# it was refused with CS_UNSTABLE while the first was built and fired (test matches 24.10.2026). That column is
# the seam where the back part of the tower (leaning 25-30 more) meets the front part: its cells are squeezed.
_V_LARGE_TOGWM2 = [(-3200, -20, 0.5), (-3200, -145, 0.5)]
# The cannon storeys (floors 5 and -120) are 125 high instead of 100: the cannon's box reaches ~90 above its
# floor, and the game turns struts a device overlaps into background bracing, on which nothing can be placed
# (test match 24.10.2026: the floor of the second cannon, 100 above the first, had become background bracing).
# The sniper storey below them (floor 105, front column) is 125 high too: a sniper there was refused with
# CS_UNSTABLE in both tests with 100-high storeys. Rows above the starting fort: 205, 105, -20, -145, -270,
# -370 (tower roof); the 155x125 cells get 199-long diagonals (MAX_LINK 205).
# Less load on the starting fort's prow (it hangs over the cliff; test match 24.10.2026: its armour chain reached
# 0.97 of its breaking limit after the first cannon was placed and the fort collapsed at 7.8 min, without enemy
# fire): no prow storeys, no woodspam base on the prow, cannons at LinkT 0.5 instead of 0.75 (ToGWM2).
_V_HIGH_ROWS = [-500, -370, -270, -145, -20, 105, 205, 308, 405, 503, 602, 700]
# Defence (as in Vanilla-2): the roof turbines stand in a hidden cage, a storey of background bracing on the tower
# roof (130 high: a turbine is 127, two stacked sandbags 2 x 51), through which the wind blows and the player cannot
# see; its front cell (x -3100..-2945) is split for two stacked sandbags in front of the turbines (128 from the
# nearest one; devices at one height need ~90). That cell held a turbine: two turbines remain (the seam column
# x -3300..-3200 refuses them), upgraded late (67.5 each instead of 45).
_V_TALL_HIGH = _union(_box(-3400, -2945, -370, 205), _box(-3400, -2945, -500, -370))
_V_CAGE_HIGH = {"turbine_floor_y": -370, "hidden_box": (-3400, -2945, -500, -370),
                "split_cell": [(-3100, -500)], "sandbag_slots": [(0, "floor", 0.6), (0, "mid", 0.6)],
                "tower_connect": {"base_y": 205, "storeys": 2, "skip_floors": (-370,)}}
# The front cell on the starting fort's front post (x -3100..-2945, floor 105) refused the early sniper with
# CS_UNSTABLE in every test match, also with a 125-high storey (24.10.2026: the AI gave up after 120 s; the links
# at its front node were strained to 1.79 of their planned length); snipers stay out of it (a machine gun takes it).
# split_doors: the doors of the sniper and the heavy weapons only as long as the shot needs (Vanilla-2's sniper door,
# 61.5 instead of 99, fired 124 shots in a test match), two in a row (door_layers) against the AP sniper
_V_HIGH_CFG = dict(_V_CAGE_HIGH, **{"rows": _V_HIGH_ROWS, "large_cells": _V_LARGE_TOGWM2, "turbine_roof_max_y": -370, "split_doors": True,
               "door_layers": 2,
               "weapon_avoid": [(-3100, 105, {"sniper"})],
               # the roof turbine on the seam column (x -3300..-3200, where the back and front parts of the tower
               # meet) was refused with CS_UNSTABLE in every test match (24.10.2026: three tries, the AI gave up
               # after 120 s); the cage has two turbines without it and the sandbags' cell
               "turbine_avoid": [(-3300, -370)],
               "large_top_min": -270, "large_top_max": -145,
               "woodspam": {"wall_x": -2945, "layers": [-2905, -2865], "rows": [-370, -270, -145],
                            "base": []}})
# The starting fort's lower front (y 411..700, face x -2892..-2900) and the ground storey with the mines behind it: two
# woodspam layers hanging in front of the face (the rock ends there), the band 411..505 background bracing (the
# starting fort's machine gun on its strut at y 505 fires through it). The game turns the ground storey's struts over
# the mines into background bracing, so that storey holds the whole fort up on see-through wood: in a 1v2 match
# (29.10.2026, ~460 and ~508 s) one firebeam and one laser sweep along it, y ~650, cut every post from the front to the
# back and both forts fell within 1.3-1.8 s (Vanilla-3 had no woodspam there, Vanilla-6 three layers). Three more
# layers across the ground storey only (_V_MINE_ROW_WS, hanging from the outer layer like Vanilla-6's frontlayer),
# affordable with the footing below.
# Both in triangles (pattern "tri", one diagonal per cell): physics.py +0.03..0.04 against X-bracing, but the struts
# saved pay for two more mine-row layers (2 + 3 triangle layers cost about as many actions as 2 + 1 crossed ones).
_V_LOWER_FACE_WS = {"wall_x": -2896, "layers": [-2852, -2812], "rows": [411, 505, 602, 700], "base": [],
                    "outside": {411: "backbracing", 505: "bracing", 602: "bracing"}, "pattern": "tri"}
_V_MINE_ROW_WS = {"wall_x": -2812, "layers": [-2772, -2732, -2692], "rows": [602, 700], "base": [],
                  "outside": "bracing", "pattern": "tri"}
# A foundation on the rock in front of the first free mine site (x -3029), braced up to the starting fort's lower front
# nodes 41 (y 602) and 46 (y 505), before anything else: the front ground post 40-41 carried the fort's front and all
# the hanging woodspam alone (physics.py: 0.94 on Vanilla-6, 0.66 with the footing). A large player fort on Vanilla
# rests on a node between every pair of mines. Tying the woodspam back up into the prow or the starting fort instead
# changed nothing (0.95-0.96: they hang off the same front), and a counterweight on the back block can't help either
# (foundations are fixed, the fort can't tip). The foundation is created by node 41's brace: a strut along the rock from
# the front ground node to it was refused with CS_OBSTRUCTION in both test matches (29.10.2026).
# Before it, Michael's hub (2v6 match 30.10.2026, built at 17-26 s right after his workshop): a node inside the starting
# fort's two lower front storeys, six background-bracing spokes to the front nodes around it (46, 47, 42, 40, 51, 50).
# It ties those storeys into one stiff block; physics.py max stress Vanilla-2/-5/-6 0.65/0.69/0.68 -> 0.47/0.48/0.53,
# the 2v6 plans 0.64-0.83 -> 0.47-0.61 (Vanilla-3's peak is in its tower). Background bracing: the starting fort's
# machine gun (strut 47-46 at y 504) fires through the spokes to 50 and 51
_V_HUB_NODE = (-2949, 532)
_V_HUB = [((-2895.38, 505.41), _V_HUB_NODE, "backbracing")] + [
    (_V_HUB_NODE, p, "backbracing") for p in ((-2996.23, 503.57), (-3001.26, 700.0), (-2900.0, 700.0),
                                              (-2993.3, 407.38), (-2892.17, 411.07))]
_V_FOOTING = _V_HUB + [((-2897.92, 602.28), (-2958, 700), "armour"),
                       ((-2895.38, 505.41), (-2958, 700), "bracing")]

VANILLA_VARIANTS = {
    # Every variant ends with a late-game block (more anti-air, more weapons, upgrades), so the AI
    # does not run out of things to build while metal piles up (test match 22.10.2026: plan done
    # after 5.4 min, then minutes at the storage cap). The raised back towers give extra front
    # cells that look out over the deck.
    "artillerie": {
        "title": "Sniper and mortar rush: hidden mortar nest and turbine gallery behind sandbags, sniper on the starting fort",
        "shape": _V_RUSH_DECK,
        "tech_slots": {"upgrade": [((-3200, 600), (-3098, 602), 0.02)]},
        # the sniper takes the front column on the starting fort's roof beam (weapon_cells). The game allows one
        # device per strut (test match 25.10.2026: sandbags planned beside the mortars on their struts took both,
        # no mortar was placed): the nest floor over the front column is built in two halves (split_edges, braced
        # down to the starting fort's roof posts), one mortar on each (mortar_slots); the prow's nest cell is split
        # at half height (split_cell) and carries two stacked sandbags in front of both mortars (sandbag_slots).
        # Behind the nest, on the same floor (y 105), the turbine gallery: turbines on the floor of an open storey of
        # background bracing (wind passes through it, nothing rests on it), its front cell (x -3200..-3100) split for
        # two stacked sandbags against sniper fire. Nest and gallery are one hidden storey (hidden_box), 130 high
        # (rows): each sandbag half 65 (box 51; a 100-high split cell refused the upper sandbags, test match
        # 25.10.2026), a turbine 127; 135 would make the 155-wide nest cell's diagonal longer than MAX_LINK. Two storeys only: the roof turbines of the five-storey tower waited for the
        # whole back block (~165 struts; storeys above the second wait for the first two over the full width,
        # tower_connect), the gallery needs ~30
        # the prow storey (on the starting fort's roof) stays a fire lane for the sniper behind it (lane_cells).
        # The machine guns (anti-air) stand on the gallery roof, the only free place of the low fort (not on the nest
        # roof: the mortar shells pass through it): the first one as soon as that roof stands, the second late; both
        # become miniguns. The starting fort's machine gun (lower front, not in the sniper's way) stays
        "roof_weapons": {"machinegun"},
        "cfg": {"small_low_first": True, "weapon_pick_best": True,
                "rows": [-425, -325, -225, -125, -25, 105, 205, 308, 405, 503, 602, 700],
                "roof_weapon_cells": [(-3200, -25), (-3400, -25)],
                # the sniper at LinkT 0.7 (was 0.5): its muzzle ~44 behind the door instead of ~74, where the game's
                # clear corridor around the shot is narrowest (FireClearanceOffsetInner 20 at the muzzle, 40 at 1000);
                # its body still overlaps the post at x -2945, which the game then turns into background bracing
                "weapon_cells": [(-3100, 205, "sniper", 0.7)],
                "lane_cells": [(-2945, 205)],
                # a second door 50 in front of the sniper's (split_doors finds the split_edges door and keeps it whole):
                # the AP sniper shoots through one door (2v2 of 28.10.2026)
                "split_doors": True, "door_layers": 2,
                "rebrace_after_mine": [],
                "hidden_box": (-3500, -2845, -25, 105),
                "split_edges": [{"a": (-3100, 105), "b": (-2945, 105), "mid": (-3022, 105),
                                 "braces": [((-3093.19, 205.21), "backbracing"), ((-2945.11, 206.49), "backbracing")]},
                                # the sniper's door: the prow storey's front post only as a door where the shot passes
                                # (barrel ~50 above its strut, y ~155): door 61.5 long (y 204..142.5, ~1.2 s to open
                                # at DoorSpeed 50 instead of ~2 s for the whole 99), armour above it (37.5, the
                                # minimum strut length); the mid node braced to the storey's back corners
                                {"a": (-2846.18, 203.99), "b": (-2845, 105), "mid": (-2845, 142.5),
                                 "materials": {"a": "door", "b": "armour"},
                                 "braces": [((-2945.11, 206.49), "backbracing"), ((-2945, 105), "backbracing")]}],
                # at the outer ends of the halves: 116 apart like the game's own plans; 77 apart (LinkT 0.5 each) the
                # second was refused with CS_UNSTABLE, later CS_OCCUPIED (two test matches, 25.10.2026)
                "mortar_slots": [((-3100, 105), (-3022, 105), 0.25), ((-3022, 105), (-2945, 105), 0.75)],
                "split_cell": [(-2945, -25), (-3200, -25)],
                # devices at the same height need ~90 between them: the gallery's lower sandbags 70 from the first
                # mortar were refused (CS_OBSTRUCTION, then CS_UNSTABLE; test match 25.10.2026), the nest's 89 from
                # the second mortar were placed. Lower gallery sandbags at x -3170 (90 from the mortar), the turbines
                # at -3465, -3365, -3265 (100 apart, 95 from the sandbags)
                "sandbag_slots": [(0, "floor", 0.7), (0, "mid", 0.7), (1, "floor", 0.3), (1, "mid", 0.5)],
                "turbine_floor_y": 105, "turbine_floor_t": 0.35,
                # woodspam, never in the turbines' wind (in the hidden storey it stood at their hub height, 460-600
                # in front of them), both regions early, right after the gallery's sandbags (the reactor's front was
                # where the player broke through in both lost test matches): 0 = two layers in front of the starting
                # fort's prow below the deck (y 205..310, in front of the reactor); 1 = two layers hanging in front of
                # the starting fort's lower front (y
                # 411..700, the face at x -2892..-2900, so the layers at -2852/-2812 keep every strut at least 40; the rock
                # ends there), early: in a test match one laser beam
                # cut through that unprotected face at ~451 s and the starting fort with the reactor collapsed
                # within 2 s. The band 411..505 stays background bracing: the starting fort's machine gun (strut at
                # y 505) fires through it
                "woodspam": [{"wall_x": -2845, "layers": [-2805, -2765], "rows": [205, 310], "base": [],
                              "outside": "bracing"},
                             _V_LOWER_FACE_WS, _V_MINE_ROW_WS],
                "footing": _V_FOOTING,
                # one diagonal per cell (two triangles) instead of an X: physics.py on 29.10.2026, Vanilla-2/-5/-6
                # 17-19 % less wood (440-490 metal, ~2200 energy) and 30-32 fewer actions, max stress 0.03-0.06
                # lower (lighter) under both spring laws; struts are 80-88 % of the fort's weight
                "single_diagonal": True},
        "plan": [
            # sniper and mortar rush: the workshop (60 s) sets the pace for the mortars. The workshop at once (the
            # inner armour in front of the reactor is kept: rebrace_after_mine off; sold for the rush, it fell first
            # when the player's rockets broke through to the reactor, test match 25.10.2026); the sniper (100 m / 300 e, no tech), the deck and the nest's sandbags (0 m / 300 e)
            # while the workshop builds; the mortars (200 m / 1000 e each) as soon as it is finished. Placed before
            # their sandbags, both mortars were destroyed 3-5 s later by the player's machine guns, whose fire passes
            # the background bracing of the nest (test match 25.10.2026); the second mortar once refused beside the
            # sandbags stood 77 from the first, now 116 (89-90 from the sandbags worked)
            ("tech", ["workshop"]),
            ("weapons", ["sniper"]),
            ("defence", ["sandbags", "sandbags"]),
            ("weapons", ["mortar", "mortar"]),
            # then metal: all three free mine sites (300 m each, +4 metal/s) before the turbines and the gallery.
            # With the mines after the upgrade centre the first one came at 347 s, metal stayed below 150 for 62% of
            # the match and the plan stalled for 4 minutes, while energy stood at 2400-5000 and at its cap from 260 s
            # (15th test match, 25.10.2026; the player had six mines after 55 s)
            ("eco", ["mine", "mine", "mine"]),
            # then energy: each mortar shot costs 200 energy and every strut 0.5 per unit length (with the roof
            # turbines waiting for the tower, energy once ran down to 2-20); the first turbine, the gallery's
            # sandbags, then more turbines
            ("eco", ["turbine"]),
            ("defence", ["sandbags", "sandbags"]),
            ("defence", ["woodspam"]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine", "turbine"]),
            # the upgrade centre, then what needs no tech while it builds (60 s): every upgrade waits until it is
            # finished, and the AI waits on a planned upgrade without moving on (test match 25.10.2026: upgrade
            # centre placed at 254 s, the heavy mortars only at 306 s, with just a battery in between)
            ("tech", ["upgrade"]),
            ("eco", ["battery", "store"]),
            ("aa", ["machinegun"]),
            # late game: first the mortars (heavy mortars) and the sniper (AP sniper), then the miniguns (both
            # machine guns on the gallery roof upgraded), then the woodspam
            ("upgrades", ["mortar2", "mortar2"]),
            ("upgrades", ["sniper2"]),
            ("upgrades", ["minigun", "minigun"]),
            ("defence", ["woodspam"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2"]),
            ("eco", ["battery"]),
            ("upgrades", ["mine2", "mine2"]),
            ("defence", ["woodspam"]),
        ],
    },
    "kanone20mm": {
        "title": "20mm rush (weapon_pack): workshop, munitions plant and the first 20mm cannon before anything else",
        "shape": _union(_V_TALL_HIGH, _V_BACK),
        # the first 20mm stands low, on floor 105 of the column right behind the starting fort (x -3200..-3100,
        # a 125-high storey), the second one storey higher (that column hangs on the starting fort's back posts:
        # ~3 struts per cell). The munitions plant keeps its proven slot two columns back: on the bottom floor of
        # the column right behind the starting fort, next to the workshop, it was refused with CS_UNSTABLE
        # (test match 24.10.2026: no stress, no sag; its body beside the workshop, its 170-high box over the
        # workshop's strut) and the AI gave up on it
        # the machine gun stays out of the sniper's cell (front column, floor -145): the sniper was built there,
        # while one on the top front cell (floor -270) was refused once the tower stood below it
        # the sniper at LinkT 0.28 (was 0.5): the brace of its split door (from the door's top node back to the cell's
        # top corner) then clears its box; its muzzle is still ~12 behind the door
        # woodspam: 0 = the tower front, 1 and 2 = the starting fort's lower front and the mine row (built early)
        "cfg": dict(_V_HIGH_CFG, large_cells=[(-3200, 105, 0.5), (-3200, -20, 0.5)], support_cheapest=True, sniper_t=0.28,
                    weapon_avoid=_V_HIGH_CFG["weapon_avoid"] + [(-3100, -145, {"machinegun"})],
                    woodspam=[_V_HIGH_CFG["woodspam"], _V_LOWER_FACE_WS, _V_MINE_ROW_WS],
                    footing=_V_FOOTING,
                    # one diagonal per cell, except the tower up to the sniper's storey and the column under it
                    # down to the ground, which carry the 20mm cannons (physics.py max stress, two spring laws:
                    # all X 0.79 / 0.75, one diagonal everywhere 0.85 / 0.74, X in the tower only 0.80 / 0.81,
                    # this 0.76 / 0.72 with 15 actions less)
                    single_diagonal=True, crossbrace_keep=[(-3400, -2945, -270, 700)],
                    # the 20mm's shell (6000 per second) falls ~460 over the 5800 to the lower enemy fort, ~610 over the 6700 to
                    # the upper one: from the lower spot it needs -2..10 degrees for the first and 8..18 for the second. The
                    # doors cut to the barrel left 3.4-4 (2v2 of 07.11.2026: only the lower region of the lower fort). Whole
                    # post doors, outer doors on the 20 degree line; the rest is the floor above: 14 and 17 degrees. No tie
                    # between the outer doors: it would cross them, and physics.py peaks at 0.55 without it (0.74 before)
                    door_aim_up={"cannon20mm": 20, "sniper": 9}, door_aim_whole=("cannon20mm",), door_layer_tie=False),
        "plan": [
            # 20mm rush: the tech chain (workshop 60 s, munitions plant 90 s, 20mm 70 s) sets the pace, the starting
            # economy (601 m / 3004 e, +13 m/s, +100 e/s, caps 900 / 5000) pays for it on time if nothing else
            # comes first (economy model: first shot ~225 s instead of ~450 s). The armour sale and the workshop
            # at once; the struts for the munitions slot while the workshop builds; the munitions plant needs the
            # whole 5000 energy cap; a mine and a battery and the cannon's cell from the surplus while it builds
            ("eco", ["rebrace"]),
            ("tech", ["workshop"]),
            ("tech", ["munitions"]),
            ("eco", ["mine", "battery"]),
            ("weapons", ["cannon20mm"]),
            # then the economy and the tower; the first turbine in the hidden cage on the tower roof, then the two
            # stacked sandbags in front of it
            ("eco", ["turbine"]),
            ("defence", ["sandbags", "sandbags"]),
            ("aa", ["machinegun"]),
            ("eco", ["mine"]),
            # the lower front and the mine row: the whole fort stands on that storey (lost to one laser sweep at ~460 s)
            # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
            ("defence", ["sell:machinegun", "woodspam:1", "woodspam:2"]),
            ("weapons", ["sniper"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            # two turbines fit in the cage: upgraded ones instead of more (67.5 energy instead of 45); the upgrade
            # centre first, then what needs no tech while it builds (60 s)
            ("tech", ["upgrade"]),
            ("eco", ["store", "battery"]),
            ("aa", ["machinegun"]),
            ("weapons", ["sniper"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("defence", ["woodspam"]),
            ("weapons", ["cannon20mm"]),
            # late game: more anti-air, the woodspam completed
            ("aa", ["machinegun"]),
            ("defence", ["woodspam"]),
        ],
    },
    # Vanilla-4 (cannon deck) removed on 28.10.2026; the placeholder keeps Vanilla-5 and -6 at their numbers
    "kanone": None,
    # Vanilla-5, rockets (replaces the laser rush: a laser took ~5 minutes on Vanilla and lost four test matches, 25.10.2026):
    # EMP rockets as early as possible, a smoke launcher and anti-air, later upgraded to rockets. The smoke goes up
    # first, so the enemy's anti-air cannot see the rockets (ai.lua, Fire.SmokeCover); the EMP rockets fire already
    # while the upgrade centre is built. Vanilla-2's low fort (the most tested layout), without its sniper and mortars;
    # the armoury on the starting fort's proven workshop slot (no workshop needed), so it costs no structure.
    # A rocket needs a free lane ahead, like a 20mm, cannon or laser (no other rocket or smoke launcher in its row), and
    # a short door in front of it like a sniper (split_doors). Two storeys over the starting fort like Vanilla-2, both
    # 130 high (rows 205, 75, -55; a rocket's box is 112): EMP rocket 1 on the starting fort's roof beam, where
    # Vanilla-2's sniper stood (124 shots through its split door), firing through the prow's deck cell; EMP rocket 2 in
    # the nest above it, firing through the prow's nest cell, its door cut into that post (door_posts) with background
    # bracing around it (the hidden storey: the gallery turbines need the wind); the smoke launcher on the nest roof
    # (y -55), in neither rocket's row; flak and the machine gun on the gallery roof (they fire at the sky).
    # The first rocket layout (26.10.2026) put a third storey on the prow for rocket 2: the armoury was refused on the
    # starting fort's workshop slot (CS_UNSTABLE, the strut behind it strained to its limit), so no weapon was built,
    # and the 360-high front stack swayed 30-40 (Vanilla-6: 20-33); the player's 8 rockets brought it down at 394 s.
    "rockets": {
        "title": "Rocket rush: armoury, two EMP rockets behind short doors one above the other, smoke on the nest roof, flak behind",
        # plus one small storey on the gallery's back corner for the smoke launcher (its own row, see below)
        "shape": _union(_box(-3500, -2845, -55, 205), _V_BACK, _box(-3500, -3400, -155, -55)),
        # the armoury on the munitions slot (same size; the munitions plant was built there in Vanilla-3/-4)
        "tech_slots": {"armoury": [((-3400, 602), (-3299, 604), 0.49)],
                       "upgrade": [((-3200, 600), (-3098, 602), 0.02)],
                       # the beams' tech in the back block (the factory's proven slot is the upgrade centre's): the
                       # workshop at x -3600..-3420, clear of the armoury's 170-high box, the factory a storey higher
                       "workshop": [((-3600, 503), (-3500, 503), 0.9)],
                       "factory": [((-3500, 405), (-3400, 405), 0.5)]},
        "roof_weapons": {"machinegun"},
        # Vanilla-2's config with these changes (merged below the table)
        "cfg": {
            "mortar_slots": [], "split_edges": [],
            # no top cell reserved for the smoke launcher (lobbed): the reservation took a rocket's cell
            "reserve_mortar": False,
            # doors only as long as the rockets' shots need, like the snipers' (split_doors); two in a row: the AP
            # sniper shot through the single doors and destroyed 8 EMP rockets (2v2 match 28.10.2026). Not for rocket 2
            # in the nest: its outer door hangs 50 in front of the prow's top and physics.py lets the fort fall (the
            # starting fort's lower front strut 40-41, already 0.94 without layers); with rocket 1's layer alone 0.97
            "split_doors": True, "door_layers": 2, "door_layer_skip": [(-2845, 75)],
            "rows": [-445, -345, -245, -155, -55, 75, 205, 308, 405, 503, 602, 700],
            # LinkT 0.7 like Vanilla-2's sniper: the barrel (60) ends ~85 behind the door
            "weapon_cells": [(-3100, 205, "rocketemp", 0.7), (-3100, 75, "rocketemp", 0.7)],
            "lane_cells": [(-2945, 205), (-2945, 75)],
            "hidden_box": (-3500, -2845, -55, 75),
            # rocket 2's door in the nest prow's front post (background bracing in the hidden storey), background
            # bracing around it: a full door there blocked the gallery turbines' wind on the right side
            "door_posts": [(-2845, -55, 75)],
            "door_rest": [((-2845, -55, 75), "backbracing")],
            # the gallery's split cell only (the nest's prow cell is rocket 2's lane)
            "split_cell": [(-3200, -55)], "sandbag_slots": [(0, "floor", 0.3), (0, "mid", 0.5)],
            "turbine_floor_y": 75,
            # flak early on the nest roof, behind the armour shield (third test: ~15 heavy mortar shells brought the
            # front stack down; anti-air shoots the shells, an armour roof does not stop them). A weapon blocks the
            # line of fire of every weapon behind it in its row: on the gallery roof behind the flak the smoke launcher
            # could not fire toward the enemy fort, so it stands on one more storey on the gallery's back corner
            # (x -3500..-3400, roof y -155), over the back block's solid column; the machine gun (anti-air only) may
            # stand behind the flak
            "weapon_slots": [((-3100, -55), (-2945, -55), 0.5, "flak"),
                             ((-3500, -155), (-3400, -155), 0.5, "smokebomb")],
            "roof_weapon_cells": [(-3300, -55), (-3200, -55)],
            # the smoke launcher's storey rests on the gallery only (like the tower cage on Vanilla-3)
            "tower_connect": {"base_y": 205, "storeys": 2, "skip_floors": (-55,)},
            # the player's brace across the starting fort's two lower storeys (217-218 long in the game, which allows 218)
            "long_struts": [((-2996, 504), (-2900, 700))],
            # the firebeam (surplus module) in front of the fort like 2v6-4's: on the mine row's top strut, which is one
            # 120-wide layer so it carries the firebeam (50 to each side of its LinkT point), its own row (y 602)
            "woodspam": [{"wall_x": -2845, "layers": [-2805, -2765], "rows": [205, 310], "base": [],
                          "outside": "bracing"},
                         _V_LOWER_FACE_WS, dict(_V_MINE_ROW_WS, layers=[-2692])],
            "weapon_struts": [((-2812, 602), (-2692, 602), 0.45, "firebeam")]},
        "plan": [
            # the armoury, a mine while it builds, the long brace, the EMP rockets (deck, nest) with their lanes and
            # doors, then the flak behind its shield (the shield first: placing the flak turns the armour in front of
            # it into a door it opens), then energy: the rockets cost energy per shot (second test: with the first
            # turbine at 293 s energy stayed below 900 from 90 to 330 s while metal sat at its cap)
            ("tech", ["armoury"]),
            ("eco", ["mine"]),
            # a long background brace through the starting fort's front column, from its node at y 504 down to the
            # front ground node: the player builds it early in every match (16-74 s); the starting fort has nothing
            # across those two storeys, and its lower front gave way in two lost matches (Vanilla-6, Vanilla-5)
            ("struts", [((-2996, 504), (-2900, 700), "backbracing")]),
            # the rockets' lanes with their doors before the rockets (left to the final pass, the doors came only at the
            # end of the plan; built right after the rockets, the player's sniper destroyed both under construction
            # 2 and 5 s after placing, before their doors stood, 2v2 match 30.10.2026)
            ("build", [(-2945, 205), (-2945, 75)]),
            ("weapons", ["rocketemp", "rocketemp"]),
            # the upgrade centre right after the EMP rockets, the flak and the first turbine while it builds (60 s), then
            # the rockets, then the mines: on 2v6 Vanilla the upgrade centre came at 270-392 s behind a turbine and two
            # mines and the rockets late or never; moved up there, the rockets came at 238/247 s (match 30.10.2026)
            ("tech", ["upgrade"]),
            # the flak's shield: a full-height door (130, the flak stands ~118 tall) the AI opens to fire, like the
            # machine guns' full doors; the 65-high shield before let the player snipe the flak above it (fourth test)
            ("struts", [((-2945, -55), (-2945, -185), "door"), ((-2945, -185), (-2845, -55), "backbracing")]),
            ("aa", ["flak"]),
            ("eco", ["turbine"]),
            ("upgrades", ["rocket", "rocket"]),
            ("eco", ["mine", "mine"]),
            # the gallery with its sandbags, anti-air on its roof behind the rockets (flak first, then the machine gun;
            # the gallery roof needs ~90 actions of support from the back block, so until then the starting fort's
            # machine gun covers the sky), woodspam in front of the reactor and the lower front
            ("defence", ["sandbags", "sandbags"]),
            # the smoke launcher on its storey on the gallery's back corner (its arc passes over everything ahead)
            ("weapons", ["smokebomb"]),
            # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
            ("defence", ["sell:machinegun", "woodspam"]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine", "turbine"]),
            ("eco", ["battery", "store"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2"]),
            ("eco", ["battery"]),
            ("upgrades", ["mine2", "mine2"]),
            ("defence", ["woodspam"]),
            # the firebeam's tech last (workshop 400 m / 2000 e, factory 800 m / 6000 e, 60 s each): in the two matches
            # of 30.10.2026 the plan was finished at 525-590 s and the AI then sat at its storage caps (1200 / 9000) for
            # 3-6 minutes until the player's laser and firebeams broke through
            ("tech", ["workshop", "factory"]),
        ],
        # the firebeam (400 m / 3000 e) once the plan is built and the storage keeps filling up (Surplus,
        # .dev/docs/ai.md), on the mine row with a door in front of it, a wooden roof and a background diagonal like
        # 2v6-4's (match 31.10.2026: in at 635 s, built 727 s, 11 shots). A laser under the reactor (nodes 52-51,
        # y ~405) was refused with CS_UNSTABLE in the same match (the starting fort's struts below node 51 strained to
        # 1.017) and dropped
        "modules": [
            {"name": "firebeam", "after": 23, "trigger": {"surplus": {"metal": 500, "energy": 3500, "seconds": 20}},
             "plan": [("struts", [((-2692, 602), (-2692, 497), "door"), ((-2812, 505), (-2692, 497), "bracing"),
                                  ((-2812, 602), (-2692, 497), "backbracing")]),
                      ("weapons", ["firebeam"])]},
        ],
    },
}


VANILLA_VARIANTS["rockets"]["cfg"] =dict(VANILLA_VARIANTS["artillerie"]["cfg"], **VANILLA_VARIANTS["rockets"]["cfg"])

# Vanilla-6, the modular fort: Vanilla-2's low fort (the most tested layout: the hidden mortar nest and turbine gallery
# two storeys over the starting fort, nothing in the mortars' arc), but its weapons are reactive build modules
# (.dev/docs/ai.md). The fixed core builds the economy, the tech, the defence and the empty slots the weapons need (the
# sniper's cell, the nest cell with the mortar struts, the gallery roof). Each module goes in when the player builds
# what it answers, and at the latest at its time, so the AI reaches its goal also against a player who builds
# nothing: an artillery fort (sniper, two mortars, anti-air, then heavy mortars, an AP sniper, more anti-air and
# miniguns). The times set the order without threats; the player's devices pull a module forward. A fixed plan loses
# to whatever the player picks against it (Vanilla-5: four lost matches against four different weapons).
_V6_MISSILES = ("missile", "missile2", "missileinv", "missile2inv", "rocket", "rocketemp")
VANILLA_VARIANTS["modular"] = {
    "title": "Modular fort: Vanilla-2's low fort as a core, its weapons as reactive modules",
    "shape": VANILLA_VARIANTS["artillerie"]["shape"],
    "tech_slots": VANILLA_VARIANTS["artillerie"]["tech_slots"],
    "roof_weapons": {"machinegun"},
    # the sniper's door over the whole post, not Vanilla-2's 61.5 under 37.5 of armour: that left 4 degrees up, the shell
    # needs -5..7 for the lower enemy fort and 4..14.5 for the upper one (see Vanilla-3's 20mms)
    "cfg": dict(VANILLA_VARIANTS["artillerie"]["cfg"],
                split_edges=[e for e in VANILLA_VARIANTS["artillerie"]["cfg"]["split_edges"] if e["mid"] != (-2845, 142.5)],
                door_aim_up=8, door_aim_whole=("sniper", "sniper2")),
    "plan": [
        # core: the workshop (mortars need it, 60 s), the nest's sandbags (0 metal) and the two weapon cells over the
        # starting fort (the sniper's cell on its roof beam, the nest cell with the split mortar struts above it)
        ("tech", ["workshop"]),                                     # 1
        ("build", [(-3100, 205, "sniper"), (-3100, 105)]),          # 2 (before anything builds the sniper's cell)
        ("defence", ["sandbags", "sandbags"]),                      # 3
        # metal first (15th Vanilla-2 test: with the mines late the AI starved), then energy and the gallery
        ("eco", ["mine", "mine", "mine"]),                          # 4
        ("eco", ["turbine"]),                                       # 5
        ("defence", ["sandbags", "sandbags"]),                      # 6
        # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
        ("defence", ["sell:machinegun", "woodspam"]),               # 7
        ("eco", ["turbine", "turbine"]),                            # 8
        ("tech", ["upgrade"]),                                      # 9
        ("eco", ["battery", "store"]),                              # 10
        ("upgrades", ["turbine2", "turbine2", "turbine2"]),         # 11
        ("eco", ["battery"]),                                       # 12
        ("upgrades", ["mine2", "mine2"]),                           # 13
        ("defence", ["woodspam"]),                                  # 14
    ],
    # "after": generated on the core as it stands after that many steps (its cells built, nothing duplicated)
    "modules": [
        # the sniper answers snipers and heavy direct weapons (it outranges them and hits a laser while it is built)
        {"name": "sniper", "after": 3,
         "trigger": {"types": ("sniper", "sniper2", "laser", "firebeam", "cannon", "cannon20mm"), "count": 1, "time": 45},
         "plan": [("weapons", ["sniper"])]},
        # two mortars on the nest's split struts: counter-battery and the fort's offence
        {"name": "artillery", "after": 3, "trigger": {"types": ("mortar", "mortar2"), "count": 1, "time": 150},
         "plan": [("weapons", ["mortar", "mortar"])]},
        # anti-air on the gallery roof against missiles and rockets (the gallery's front cell needs ~90 actions of
        # support from the back block, so it comes with the gallery's sandbags; until then the starting fort's
        # machine gun)
        {"name": "antiair", "after": 6, "trigger": {"types": _V6_MISSILES, "count": 1, "time": 240},
         "plan": [("aa", ["machinegun"])]},
        {"name": "heavyartillery", "after": 9, "trigger": {"time": 330, "after": "artillery"},
         "plan": [("upgrades", ["mortar2", "mortar2"])]},
        {"name": "antiair2", "after": 8, "trigger": {"types": _V6_MISSILES, "count": 3, "time": 420, "after": "antiair"},
         "plan": [("aa", ["machinegun"])]},
        {"name": "sniper2", "after": 9, "trigger": {"types": ("sniper2", "laser", "firebeam"), "count": 2, "time": 450,
                                                    "after": "sniper"},
         "plan": [("upgrades", ["sniper2"])]},
        {"name": "miniguns", "after": 9, "trigger": {"time": 540, "after": "antiair2"},
         "plan": [("upgrades", ["minigun"])]},
        # late game: in the first test match (26.10.2026) the plan was finished at ~485 s and the AI sat at its storage
        # caps (1200 / 9000) for six minutes while the player's machine guns and mortars wore down the starting fort's
        # lower front. Two more mortars on the free gallery-roof cells (100 from each machine gun; nothing above
        # them), their upgrade, and one more woodspam layer in front of the lower front (earlier when the player
        # has six machine guns: their fire wore it down)
        {"name": "artillery2", "after": 14, "trigger": {"time": 480, "after": "heavyartillery"},
         "variant": {"roof_weapons": {"machinegun", "mortar"}},
         "cfg": {"roof_weapon_cells": [(-3300, -25), (-3500, -25)]},
         "plan": [("weapons", ["mortar", "mortar"])]},
        {"name": "heavyartillery2", "after": 14, "trigger": {"time": 560, "after": "artillery2"},
         "plan": [("upgrades", ["mortar2", "mortar2"])]},
        {"name": "frontlayer", "after": 14, "trigger": {"types": ("machinegun", "minigun"), "count": 6, "time": 600},
         "cfg": {"woodspam": VANILLA_VARIANTS["artillerie"]["cfg"]["woodspam"] + [
             {"wall_x": -2812, "layers": [-2772], "rows": [411, 505, 602, 700], "base": [], "outside": "bracing"}]},
         "plan": [("defence", ["woodspam:3"])]},
    ],
}

# Vanilla-7 (a recorded player's fort) was removed; the placeholder keeps Bastion at number 8
VANILLA_VARIANTS["recorded"] = None

# Vanilla-8, Bastion (branch bastion, .dev/docs/bastion-plan.md): a stack of storeys over the starting fort, each with
# one direct-fire socket in its front cell, barrel at the front door (x -2945, over the rock) behind two short door
# layers; no prow storeys and no lane cells (weapons forward). Storey I (75..205) on the starting fort's roof beam:
# socket B1, the first sniper, built first (early pressure). Storey II (-55..75): socket B2. Storey III (-185..-55):
# the turbines in their own hidden storey (no weapon in it), two stacked sandbags in its front cell. On top, over the
# front column only (-315..-185): the mortar nest, sockets M1/M2 on the floor, a background roof and a door in front;
# nothing above it, so the arcs are open. The starting fort's machine gun is socket A0. The woodspam regions in front
# (prow, lower face, mine row) are the crumple zone Z0; the AI rebuilds what is shot away. Which weapon goes into a
# socket is decided by modules (later the posture engine); the plan builds the empty sockets, the economy and the tech.
_V8_ROWS = [-445, -315, -185, -55, 75, 205, 308, 405, 503, 602, 700]
# the player (04.11.2026): the hub's long struts again one cell further left, and once more, make the fort much stiffer
# upwards. Same pattern as _V_HUB, background bracing: the second right after the first shot, the third once the back
# column's nodes stand (before the workshop)
_V8_HUB2_NODE = (-3049, 532)
_V8_HUB2 = [((-2996.23, 503.57), _V8_HUB2_NODE, "backbracing")] + [
    (_V8_HUB2_NODE, q, "backbracing") for q in ((-3096.14, 502.53), (-3001.26, 700.0), (-3100.0, 700.0),
                                                (-2993.3, 407.38), (-3094.27, 403.43))]
_V8_HUB3_NODE = (-3149, 532)
_V8_HUB3 = [((-3096.14, 502.53), _V8_HUB3_NODE, "backbracing")] + [
    (_V8_HUB3_NODE, q, "backbracing") for q in ((-3200.0, 503.0), (-3100.0, 700.0), (-3200.0, 700.0),
                                                (-3094.27, 403.43), (-3200.0, 405.0))]
# What the fort's wind may start from. 6000 (after test 22, to leave the energy to the shots) locked it out: in the human match of
# 06.11.2026 the upgrade centre stood at 660 s, energy stayed under 2200 from then to the end, with 3 plain turbines and metal at its
# 1500 cap. A turbine upgrade costs 200 metal and 1000 energy and gives 22.5 energy/s, back in 44 s; a new turbine 800 and 45/s.
_V8_WIND_ENERGY = 1500
VANILLA_VARIANTS["bastion"] = {
    "title": "Bastion: one direct-fire socket per storey at the front door, turbine storey, mortar nest on top",
    "shape": _union(_V_BACK, _box(-3500, -2945, -185, 205), _box(-3500, -2945, -315, -185)),
    # the factory (posture module: lasers and firebeams for the B sockets) on Vanilla-5's slot in the back block
    "tech_slots": dict(VANILLA_VARIANTS["artillerie"]["tech_slots"],
                       factory=[((-3500, 405), (-3400, 405), 0.5)],
                       upgrade=[]),                  # no slot of its own: its modules name the place, an upgrade step must not bring one along
    "cfg": {"small_low_first": True, "weapon_pick_best": True,
            "rows": _V8_ROWS,
            # a sniper's body with its barrel reaches ~120 ahead of its strut point (rules.body_overlaps): at LinkT
            # 0.18 of the 148-wide cell the barrel ends at the front door
            "split_doors": True, "door_layers": 2, "door_brace_front": True,
            # the B doors cover every direct loadout and 9 degrees up (test 3: the snipers hit only the lower storeys); a
            # 20mm's shell falls further (Vanilla-3's 20mms): whole post doors; 12 keeps the outer door out of the turbines' wind
            "door_loadouts": True, "door_aim_up": {"default": 9, "cannon20mm": 12}, "door_aim_whole": ("cannon20mm",),
            "door_split_skip": (-185,),
            # the second doors only after the economy (test 1, 03.11.2026: with them in the opening ~1120 metal went
            # into struts before the first sniper, which stood at 60 s), 50 in front (not on the prow node 58, 100
            # out: armour arms twice as long)
            "door_layers_late": True, "door_layer_reach": 60,
            "rebrace_after_mine": [],
            # no connecting cell from storey I to the starting fort's prow top (node 58): B1's door is the front
            "no_connect": [(-2945, -2845, 75, 205)],
            "hidden_box": (-3500, -2945, -185, -55),
            "turbine_floor_y": -55, "turbine_floor_t": 0.35,
            "split_cell": [(-3100, -185)], "sandbag_slots": [(0, "floor", 0.5), (0, "mid", 0.5)],
            # the mortars at the back of the storey, their shells leave through a background roof, a door roof is a waste
            # of metal (the player, 06.11.2026); the storey's front door stops the snipers (range 6000: ~64
            # degrees, 33 forward at the roof). The two front cells stay free for a heavy weapon: its body reaches well behind its
            # strut point, a mortar in the next cell took its place (the player, 06.11.2026; tests 10-13), no mortar has to be sold.
            # 90 apart (MORTAR_SPACING), slid back to leave room for socket A2 in front of them (rules.DEVICE_CLEARANCE: at
            # 85 from M2 and 4 clear of C1's cannon the second of them was refused, 5 of 5, matches 06.11.2026)
            "mortar_slots": [((-3400, -185), (-3300, -185), 0.25), ((-3300, -185), (-3200, -185), 0.15)],
            # sockets A1 behind and A2 in front of the mortars: anti-air machine guns against the enemy's shells (the player,
            # 06.11.2026; test 2: no anti-air place, the player's mortars and heavy mortars took the fort down). They fire up
            # through a background roof. A2 at 0.03: 88 from M2, 9 clear of a cannon in C1
            "bg_roof_cells": [(-3500, -185), (-3200, -185)],
            # the munitions plant's box (module munitions, floor 602, 170 high) reaches into the cell above
            "bg_diag_cells": [(-3400, 503)], "bg_struts": [((-3400, 503), (-3300, 503))],
            # B1's cell is 148 wide, B2's 155: at 0.16 a cannon's body keeps clear of B1's door as well (the player, 05.11.2026)
            "weapon_cells": [(-3100, 205, "sniper", 0.16), (-3100, 75, "cannon20mm", 0.18), (-3100, -185, "cannon20mm", 0.18),
                             (-3500, -185, "machinegun", 0.3), (-3200, -185, "machinegun", 0.03)],
            # the nest rests on its two columns only
            "tower_connect": {"base_y": 205, "storeys": 4, "skip_floors": (-185,)},
            "support_cheapest": True,
            # in the background, like 2v6-5: solid, it stopped the B1 sniper aiming down from the upper spot (46 of 129 tries, match
            # 07.11.2026 17:38; the lower fort asks up to 13 degrees down). It no longer stops shots at the reactor behind it
            "woodspam": [{"wall_x": -2845, "layers": [-2805, -2765], "rows": [205, 310], "base": []},
                         _V_LOWER_FACE_WS, _V_MINE_ROW_WS],
            # the hub first (cheap, background bracing), the footing's armour brace after the first sniper
            "footing": _V_HUB,
            "single_diagonal": True},
    "plan": [
        ("build", [(-3100, 205, "sniper")]),                        # 1 socket B1
        ("weapons", ["sniper"]),                                    # 2 first shot
        ("struts", _V_FOOTING[len(_V_HUB):] + _V8_HUB2),            # 3 the footing's foundation and braces, second hub
        ("eco", ["mine"]),                                          # the first mine before the workshop (the player)
        ("tech", ["workshop"]),                                     # 4 (60 s: the mortars wait for it)
        ("struts", _V8_HUB3),                                       # the third hub on the workshop's back column
        # 3 mines with the two of the start, then wind first (the player, 05.11.2026; test 9: 123-570 energy at 250 s, first
        # turbine at 300-336 s), then the other mines
        # socket B2 stays empty until the first heavy weapon (module heavy1): one sniper saves its metal (the player, 05.11.2026)
        ("build", [(-3100, 75, "cannon20mm")]),                     # 7 socket B2
        # the sandbags before the first turbine, else a player snipes it (the player, 06.11.2026; test 23: turbine 112 s, sandbags 268 s)
        ("defence", ["sandbags", "sandbags"]),
        ("eco", ["turbine"]),
        ("eco", ["mine", "mine"]),                                  # 9
        # sockets M1/M2: the back column x -3200..-3100 from the rock up (the nest stands on it; on the starting
        # fort's back post alone it fell in physics.py), the turbine storey's front cell (split for the sandbags)
        # and the storey over it: the heavy weapon's cell in front, the mortars, A1 behind them
        ("build", [(-3200, 700), (-3200, 602), (-3200, 503), (-3200, 405), (-3200, 308),
                   (-3100, -185, "cannon20mm"), (-3200, -185, "machinegun"), (-3300, -185), (-3400, -185), (-3500, -185, "machinegun")]),  # 11
        ("mark", ["door_layers"]),                                  # 12 the second doors from here on
        # the first woodspam stands in the starting machine gun's line: no more use (the player, test 8)
        ("defence", ["sell:machinegun", "woodspam"]),               # 13
        # the upgrade centre and all its upgrades only after the plant and the heavy weapons (the player, 05.11.2026): module upgrade
        # the storage a plant needs (800 metal, 5000 energy; 600 and 3000 without) before the other turbines: the plant goes in as soon as the store stands
        ("eco", ["battery", "store"]),                              # 14
        ("eco", ["turbine", "turbine"]),                            # 15
        ("eco", ["battery"]),                                       # 16
        ("defence", ["woodspam"]),                                  # 17
    ],
    # the weapon places (the starting fort's machine gun A0 on its lower front strut) and the zones the AI watches
    # (x0, x1, y0, y1): Z0 the crumple zone in front of the starting fort, Z1 the socket front, Z2 the turbine storey and
    # the nest, Z3 the back of the socket storeys, Z4 the core (back block and starting fort)
    "sockets": [
                {"name": "A1", "kind": "antiair", "cell": (-3500, -185), "default": "machinegun"},
                {"name": "A2", "kind": "antiair", "cell": (-3200, -185), "default": "machinegun"},
                # the heavy weapons as far from the reactor (-3002,305) as they go: a destroyed cannon does 150 to devices within 400, the reactor has 100 hit
                # points (tests 14, 18, 19: cannon lost in B1, 120 away, reactor gone within 2 s). B1 keeps the sniper. C1 (495 away) first, then B2 (240 away,
                # no cannon), then D1 over C1 in the place of the mortars (the player, 06.11.2026). upgrade: what a socket's module picks from, what it sells for
                {"name": "B1", "kind": "small", "cell": (-3100, 205), "default": "sniper"},
                {"name": "B2", "kind": "mid", "cell": (-3100, 75), "default": "cannon20mm",
                 "upgrade": ["cannon20mm", "laser", "firebeam"], "rank": 2},
                {"name": "C1", "kind": "direct", "cell": (-3100, -185), "default": "cannon20mm",
                 "upgrade": ["cannon", "cannon20mm", "laser", "firebeam"], "rank": 1},
                {"name": "D1", "kind": "direct", "cell": (-3100, -315), "x1": -2945, "default": "cannon20mm",
                 "upgrade": ["cannon", "cannon20mm", "laser", "firebeam"], "rank": 3},
                {"name": "B3", "kind": "heavy", "cell": (-3100, 405), "default": "laser"},
                {"name": "M1", "kind": "lobbed", "cell": (-3400, -185), "default": "mortar"},
                {"name": "M2", "kind": "lobbed", "cell": (-3300, -185), "default": "mortar"}],
    # B3 (late, module heavy3): a third heavy weapon under the reactor, on the starting fort's strut y 404, firing through
    # the two slanted armour struts in front of it, made doors by the module
    # alternative weapons per socket kind, in the order the AI tries them when a socket keeps losing its weapon;
    # tag_sockets keeps those that pass rules.py in the socket
    # front strip: the starting fort's armour in front of the reactor, sold for wood while metal is short and put back
    # when it is plentiful (the player, 04.11.2026; AI: CAI_FrontStrip). Plan positions: the game renumbers node ids.
    # Only the two outer struts: each of the two storeys keeps its inner armour strut (y 306-405 and y 206-306), else a
    # buzzsaw cuts through the wood and the fort falls (the player, 05.11.2026)
    "front_strip": [((-2844.7, 309.73), (-2892.17, 411.07)), ((-2846.18, 203.99), (-2844.7, 309.73))],
    "loadouts": {"heavy": ["laser", "firebeam"], "small": ["sniper"], "mid": ["cannon20mm", "laser", "firebeam"],
                 "direct": ["sniper", "cannon20mm", "laser", "firebeam", "cannon", "machinegun"],
                 "lobbed": ["mortar", "machinegun"]},
    "zones": [{"name": "Z0", "box": (-2900, -2600, 205, 700)},
              {"name": "Z1", "box": (-3100, -2780, -55, 205)},
              {"name": "Z2", "box": (-3500, -2780, -315, -55)},
              {"name": "Z3", "box": (-3500, -3100, -55, 205)},
              {"name": "Z4", "box": (-3600, -2900, 205, 700)}],
    "modules": [
        {"name": "artillery", "socket": "M1+M2", "loadout": "mortar", "after": 11,
         "trigger": {"types": ("mortar", "mortar2"), "count": 1, "time": 75},
         "plan": [("weapons", ["mortar", "mortar"])]},
        # zone reinforcements (step 3): when the AI's hit map puts that much damage into the zone, a third woodspam
        # layer in front of the starting fort's lower face (y 411..602, on the mine row's first layer) and one more
        # in front of the prow below the deck (in front of the reactor); again while the zone keeps being hit
        {"name": "Z0face", "zone": "Z0", "after": 17, "repeat": 3, "cooldown": 60,
         "trigger": {"zone": "Z0", "damage": 300},
         "cfg": {"woodspam": VANILLA_VARIANTS["artillerie"]["cfg"]["woodspam"] + [
             {"wall_x": -2812, "layers": [-2772], "rows": [411, 505, 602], "base": [], "outside": "bracing",
              "pattern": "tri"}]},
         "plan": [("defence", ["woodspam:3"])]},
        {"name": "Z0prow", "zone": "Z0", "after": 17, "repeat": 3, "cooldown": 60,
         "trigger": {"zone": "Z0", "damage": 500},
         "cfg": {"woodspam": VANILLA_VARIANTS["artillerie"]["cfg"]["woodspam"] + [
             {"wall_x": -2765, "layers": [-2725], "rows": [205, 310], "base": []}]},
         "plan": [("defence", ["woodspam:3"])]},
        # step 4: the factory when the posture asks for heavy direct fire (Siege: a zone keeps being hit; Punish: the
        # enemy builds economy or the AI piles up metal), at the latest at 450 s; then a B socket that keeps losing
        # its sniper is rebuilt with a laser or firebeam (Prefer)
        # anti-air in A1 against shells and missiles: when the posture turns AntiArtillery or AntiAir, or the
        # enemy builds mortars or missiles. No time limit: without them the machine gun is wasted metal (the player, 06.11.2026)
        {"name": "antiair", "socket": "A1", "loadout": "machinegun", "after": 11,
         "trigger": {"types": ("mortar", "mortar2") + _V6_MISSILES, "count": 1, "postures": ("AntiArtillery", "AntiAir")},
         "plan": [("aa", ["machinegun"])]},
        # the second one, in front of the mortars, only against the enemy's mortars (the player, 06.11.2026)
        {"name": "antiair_front", "socket": "A2", "loadout": "machinegun", "after": 11,
         "trigger": {"types": ("mortar", "mortar2"), "count": 1},
         "plan": [("aa", ["machinegun"])]},
        # tech for heavy weapons: chance decides the branch (Branch: the AI draws guns or beams at the start; the player,
        # 05.11.2026). That branch's plant comes as soon as the first store stands, first in line, the plan waits behind it for the metal (test 15: waiting for
        # 640 metal behind the plan it was placed at 405 s, then 1500 metal idle at 500 s), on its own cells. The other branch's plant does not come:
        # the upgrade centre takes its place (tests 11-17). Before that the other one came
        # only from a surplus of 900 metal / 6000 energy once the first is in (the player, test 9: both first, 1600 metal, is
        # why the heavy weapons came so late). Test 3: at 450 s it came too late
        {"name": "munitions", "after": 11, "trigger": {"branch": "guns", "built": "store", "time": 1},
         "plan": [("build", [(-3400, 700), (-3400, 602), (-3300, 700), (-3300, 602)]), ("tech", ["munitions"])]},
        {"name": "factory", "after": 11, "trigger": {"branch": "beams", "built": "store", "time": 1},
         "plan": [("build", [(-3500, 700), (-3500, 602), (-3500, 503), (-3500, 405), (-3400, 503), (-3400, 405)]), ("tech", ["factory"])]},
        # a second metal store (+300): a laser costs 1000 metal, a cannon 900, the storage held ~900 (test 4: never built). At 380 s, built when
        # the plant is, so the first heavy weapon can be the dear one (plant built ~400 s, test 16). On the
        # whole plan (after 19): it must not take an eco slot the plan fills later
        {"name": "store2", "after": 17, "trigger": {"time": 380, "surplus": {"metal": 500, "energy": 3500, "seconds": 15}},
         "plan": [("eco", ["store"])]},
        # more wind for the heavy weapons (the player, 04.11.2026: storage alone gives no energy per second; test 7: 3 turbines,
        # 250-300 energy for minutes with two lasers): one more with the first heavy weapon, one with the second
        {"name": "turbine4", "after": 17, "trigger": {"heavy": 1, "afford": True},
         # its cell's outer post and diagonal in the background: the wind comes through, like the storey's others
         "plan": [("eco", ["turbine"]),
                  ("struts", [((-3500, -55), (-3500, -185), "backbracing"), ((-3400, -185), (-3500, -55), "backbracing")])]},
        {"name": "turbine4up", "after": 17, "cfg": {"prereq": {}},
         "trigger": {"after": "turbine4", "time": 1, "built": "upgrade", "afford": True, "energy_above": _V8_WIND_ENERGY},
         "plan": [("device_on", [((-3300, -55), (-3200, -55), 0.35, "turbine2")])]},
        # behind the others (the player, test 8: on the storey below there was not enough wind): one more cell at the back
        # of the turbine storey, hung on the storey's end, in the background but for its floor
        {"name": "turbine5", "after": 17, "cfg": {"prereq": {}},
         "trigger": {"after": "turbine4", "heavy": 2, "built": "upgrade", "afford": True, "energy_above": _V8_WIND_ENERGY},
         "plan": [("build", [(-3500, -55)]),
                  ("struts", [((-3500, -55), (-3500, -185), "backbracing"), ((-3400, -185), (-3500, -55), "backbracing"),
                              ((-3500, -55), (-3590, -55), "bracing"),
                              ((-3500, 75), (-3590, -55), "backbracing"), ((-3500, -185), (-3590, -185), "backbracing"),
                              ((-3590, -55), (-3590, -185), "backbracing"), ((-3500, -55), (-3590, -185), "backbracing")]),
                  ("device_on", [((-3590, -55), (-3500, -55), 0.35, "turbine"), ((-3590, -55), (-3500, -55), 0.35, "turbine2")])]},
        # batteries when the heavy weapons' shots together cost more than the storage holds (the player, test 7: two
        # lasers 10000 energy, three batteries 9000): they fire together, deep into one spot
        {"name": "battery4", "after": 17, "trigger": {"storage": True, "afford": True}, "plan": [("eco", ["battery"])]},
        {"name": "battery5", "after": 17, "trigger": {"after": "battery4", "storage": True, "afford": True},
         "plan": [("eco", ["battery"])]},
        {"name": "battery6", "after": 17, "trigger": {"after": "battery5", "storage": True, "afford": True},
         "plan": [("eco", ["battery"])]},
        # the third heavy weapon from a full storage (test 6: at the metal cap in 27 of the last 50 snapshots)
        # a laser: a 20mm's box (111 high, 90 wide) hits the plan's battery beside it and the door in front of it; the
        # laser is 101 high and fits under the reactor's floor. 1000 metal: only with the second store
        {"name": "heavy3", "socket": "B3", "loadout": "laser", "after": 17,
         "trigger": {"after": "factory", "surplus": {"metal": 1000, "energy": 6000, "seconds": 20}},
         "cfg": {"weapon_struts": [((-3094.27, 403.43), (-2993.3, 407.38), 0.45, "laser")],
                 "prereq": {}},     # module factory builds its tech; the socket's Needs make the AI wait for it
         "plan": [("struts", [((-2993.3, 407.38), (-2943.08, 312.08), "backbracing"),
                              ((-2892.17, 411.07), (-2943.08, 312.08), "door"),
                              ((-2844.7, 309.73), (-2892.17, 411.07), "door")]),
                  ("weapons", ["laser"])]},
        # the upgrade centre after the plant and the heavy weapons (the player, 05.11.2026): two stand, or the first for HeavyWait
        # seconds (test 11: a surplus trigger fired before the first, at 1370 metal); its upgrades once it stands. On the place of the plant not
        # drawn, which took a big tech device in tests 11-17 (refused at y 602 on the back column and on the rock at x -3200..-3100)
        {"name": "upgrade", "after": 15, "trigger": {"drawn": "guns", "time": 1, "heavy_done": True, "afford": True},
         "plan": [("build", [(-3500, 700), (-3500, 602), (-3500, 503), (-3500, 405), (-3400, 503), (-3400, 405)]),
                  ("device_on", [((-3500, 405), (-3400, 405), 0.5, "upgrade")])]},
        {"name": "upgrade_b", "after": 15, "trigger": {"drawn": "beams", "time": 1, "heavy_done": True, "afford": True},
         "plan": [("build", [(-3400, 700), (-3400, 602), (-3300, 700), (-3300, 602)]),
                  ("device_on", [((-3400, 602), (-3300, 602), 0.49, "upgrade")])]},
        # The turbines one at a time, before the mines: more wind is what lets the fort reach any energy limit at all. Each names
        # its strut: an "upgrades" step knows only its own module, so all three would pick the first turbine
        {"name": "turbine2a", "after": 15, "cfg": {"prereq": {}},
         "trigger": {"time": 1, "built": "upgrade", "afford": True, "energy_above": _V8_WIND_ENERGY},
         "plan": [("device_on", [((-3200, -55), (-3100, -55), 0.35, "turbine2")])]},
        {"name": "turbine2b", "after": 15, "cfg": {"prereq": {}},
         "trigger": {"after": "turbine2a", "time": 1, "built": "upgrade", "afford": True, "energy_above": _V8_WIND_ENERGY},
         "plan": [("device_on", [((-3400, -55), (-3300, -55), 0.35, "turbine2")])]},
        {"name": "turbine2c", "after": 15, "cfg": {"prereq": {}},
         "trigger": {"after": "turbine2b", "time": 1, "built": "upgrade", "afford": True, "energy_above": _V8_WIND_ENERGY},
         "plan": [("device_on", [((-3500, -55), (-3400, -55), 0.35, "turbine2")])]},
        {"name": "upgrades", "after": 15, "cfg": {"prereq": {}}, "trigger": {"time": 1, "built": "upgrade", "energy_above": 6000},
         "plan": [("upgrades", ["mine2", "mine2"])]},
        # the first heavy weapon in C1, as soon as a plant stands, with its second door; nothing is sold. The ties back from the door post stay from test 11
        {"name": "heavy1", "socket": "C1", "loadout": "cannon20mm", "after": 17, "replace": True,
         "trigger": {"tech": True, "afford": True}, "cfg": {"prereq": {}},
         "plan": [("struts", [((-3100, -185), (-2945, -315), "backbracing"), ((-3100, -55), (-2945, -185), "backbracing"),
                              ((-2945, -185), (-2895, -185), "armour"), ((-2945, -315), (-2895, -315), "armour"),
                              ((-2895, -315), (-2895, -185), "door"), ((-2945, -315), (-2895, -185), "backbracing")]),
                  ("device_on", [((-3100, -185), (-2945, -185), 0.18, "cannon20mm")])]},
        # a buzzsaw in the empty socket B2 while no plant stands (the player, 07.11.2026): workshop only, 200 metal, it shreds the
        # enemy's wood (x18.75 on bracing, x12.5 on background bracing, about nothing on anything else) and destroys itself after
        # three volleys. Its blades hit background bracing too (CollidesWithBackgroundMaterials, measured in the game): B2's lane
        # is open air with doors only, but for the background diagonal between its two door layers: the module makes it a door
        # (a CREATE_LINK on a finished strut swaps its material; the AI opens it to fire, the 20mm's later too), so it is
        # generated on the whole plan. Barrel tip at the inner door (LinkT 0.6: body 22 clear of it). EnergyAbove: its price
        # (2000) and one volley (1200). heavy2 replaces it later; the AI rebuilds a spent one (CAI_Defaults.Buzzsaw) only
        # while no plant stands
        {"name": "buzzsaw", "socket": "B2", "loadout": "buzzsaw", "after": 17, "replace": True,
         "trigger": {"types": ("turbine", "turbine2"), "count": 1, "time": 240, "built": "workshop", "no_tech": True,
                     "energy_above": 3200, "afford": True},
         "swaps": [((-2945, -55), (-2895, 66.5), "door")],
         "plan": [("device_on", [((-3100, 75), (-2945, 75), 0.6, "buzzsaw")])]},
        {"name": "heavy2", "socket": "B2", "loadout": "cannon20mm", "after": 17, "replace": True,
         "trigger": {"heavy": 1, "afford": True}, "cfg": {"prereq": {}},
         "plan": [("device_on", [((-3100, 75), (-2945, 75), 0.18, "cannon20mm")])]},
        # the third on a new storey over C1, its rear over the empty cell behind, with both others built and its price plus metal for their shots (the player, 06.11.2026).
        # The mortars go once it is placed (their shells cannot pass the storey), module mortars_off: physics.py 0.84 with it, if the game refuses it they stay
        {"name": "heavy5", "socket": "D1", "loadout": "cannon20mm", "after": 17, "replace": True,
         "trigger": {"after": "heavy2", "heavy_built": 2, "afford": True, "reserve": 300, "energy_above": 6000}, "cfg": {"prereq": {}},
         # y -438, not the grid's -445: a struts step takes a grid point for a cell's node and refuses it unbuilt; 123 high is room for every heavy weapon's box
         "plan": [("struts", [((-3100, -315), (-3100, -438), "backbracing"), ((-2945, -315), (-2945, -438), "door"),
                              ((-3100, -438), (-2945, -438), "bracing"), ((-3100, -438), (-2945, -315), "backbracing"),
                              ((-3100, -315), (-2945, -438), "backbracing"),
                              ((-3200, -315), (-3200, -438), "backbracing"), ((-3200, -438), (-3100, -438), "bracing"),
                              ((-3200, -438), (-3100, -315), "backbracing"), ((-3200, -315), (-3100, -438), "backbracing"),
                              ((-2945, -315), (-2895, -315), "armour"), ((-2945, -438), (-2895, -438), "armour"),
                              ((-2895, -438), (-2895, -315), "door"), ((-2945, -438), (-2895, -315), "backbracing")]),
                  ("device_on", [((-3100, -315), (-2945, -315), 0.18, "cannon20mm")])]},
        # an energy shield behind the sandbags, in front of the first turbine, as soon as the enemy has beams (the player, 06.11.2026; test 20: beams took the four
        # turbines in a row three times). It reflects beams (ReflectsBeams), cannon shells pass it. Length 130 (MinLength 90: the post's halves are too short),
        # 260 metal, 325 energy, 26 energy/s to run
        {"name": "shield1", "after": 17, "trigger": {"types": ("laser", "firebeam"), "count": 1},
         "plan": [("struts", [((-3100, -185), (-3100, -55), "shield")])]},
        {"name": "mortars_off", "after": 17, "retire": ("M1", "M2"), "trigger": {"after": "heavy5", "heavy": 3}, "plan": []},
    ],
}


# ----------------------------------------------------------------------------- 2v6 Vanilla (clean)
# The Vanilla plans adapted to the 2v6 map (.dev/docs/maps/2v6-vanilla.md): the same starting fort, but
#  - the next fort up stands on rock at y -300 (plan frame), all of it behind x -3592; its lowest storey (its starting
#    fort's, y -300..-398 here) never holds a weapon, its lowest one (the starting machine gun) fires at y ~-535: the fort
#    may reach up to y -400, device boxes to -450 (MAPS["Vanilla2v6"]["ceiling"]; the player, 30.10.2026);
#  - three weapon storeys over the starting fort's roof (205..80, 80..-45, -45..-175), each with a weapon in its front
#    cell, alone in its row (miniguns need a line of fire to the enemy fort), and a wind storey on top (-175..-305);
#  - the cliff wall behind the fort takes the turbines' wind from the left (rules.wind_rays with the map's terrain: 0 %
#    on the left for every turbine), a weapon's door in front of them at their height the right side (18-36 % behind a
#    sniper's 62-high door): the turbines stand in their own storey, the top one, where nothing is to their right. It is
#    fortified the way the wind allows (the player, 30.10.2026: the open roof turbines were unprotected): background
#    bracing all round (hidden; the wind passes it) and two stacked sandbags in its front cell;
#  - mortars reach downhill far and uphill little: high in the four lower AI forts they reach the front third of the
#    player's front fort T1-A, its reactor included; the player's mortar hit the lower AI forts (30.10.2026).
_V26 = VANILLA_VARIANTS
_V26_ROWS = [-305, -175, -45, 80, 205, 308, 405, 503, 602, 700]
# The wind storey: turbines on its floor (-175) at LinkT 0.35 of each cell (100 apart), its front cell (x -3100..-2945)
# split at half height for two stacked sandbags (65 per half, the sandbags' box is 51); it rests on the top weapon
# storey only (tower_connect.skip_floors)
_V26_WIND_CFG = dict(turbine_floor_y=-175, turbine_floor_t=0.35, turbine_roof_max_y=-10000, turbine_avoid=[],
                     split_cell=[(-3100, -305)], sandbag_slots=[(0, "floor", 0.6), (0, "mid", 0.6)],
                     tower_connect={"base_y": 205, "storeys": 2, "skip_floors": (-175,)})
# Low fort (plans 1 and 3): the deck 205..80 and the nest 80..-45 over x -3500..-2845, each front cell firing through
# the prow cell ahead of it (a lane with a short door, Vanilla-5); the third weapon storey -45..-175 and the wind storey
# over x -3400..-2945 like the block fort's (MAPS["Vanilla2v6"]["neighbour"]: at x -3500 its top nodes stood 92-138 from
# the next fort up's mine row, which the game refused there with CS_NOTOWNED in three matches, 30.10.2026). Rockets need
# storeys of 125 (box 112), so 125 instead of 130. The front column is X-braced:
# weapons in the third front cell (above the nest's weapon cell, whose diagonals are background bracing) were refused
# with CS_UNSTABLE in 3 of 4 forts with one diagonal (match 30.10.2026). The back block starts at x -3500: behind T2-4 the
# rock begins at y 600 right behind the rock edge (x -3600).
_V26_BACK = _box(-3500, -3100, 205, 700)
_V26_LOW = _union(_box(-3500, -2845, -45, 205), _V26_BACK, _box(-3400, -2945, -305, -45))
_V26_LOW_CFG = dict(_V26["rockets"]["cfg"], **_V26_WIND_CFG)
_V26_LOW_CFG.update(rows=_V26_ROWS,
                    # Vanilla-5's nest front post: a short door, background bracing around it (light on the prow; with
                    # armour around the door the starting fort's lower front post reached 0.84); its outer layer left out
                    door_posts=[(-2845, -45, 80)], door_rest=[((-2845, -45, 80), "backbracing")],
                    door_layer_skip=[(-2845, 80)],
                    hidden_box=[(-3400, -2945, -305, -175)], crossbrace_keep=[(-3100, -2945, -175, 205)],
                    # the wind storey's roof front is the machine gun's (alone in its row, box top -386)
                    weapon_slots=[], roof_weapon_cells=[(-3100, -305)])
_V26_LONG_BRACE = ("struts", [((-2996, 504), (-2900, 700), "backbracing")])
# Block fort (plans 2 and 4): Vanilla-3 without its tower, x -3400..-2945, the same storeys (a heavy weapon's box is
# 101-121). Heavy weapons stand at x -3200..-3100 (Vanilla-3's proven column) and fire through the 155-wide front cell
# (their lane); the front cell of a storey without a heavy weapon takes a sniper or a machine gun, its door the front
# post at x -2945. A sniper stands in the third front cell at LinkT 0.28 like Vanilla-3's (built there in the third
# match; at 0.7 it was refused with CS_UNSTABLE in both cannon forts of the second); never in the front cell on the
# starting fort's front post (floor 80 here, 105 on Vanilla: snipers refused there in every match), which takes a
# machine gun instead.
_V26_BLOCK = _union(_box(-3400, -2945, -305, 205), _V26_BACK)
# The starting fort's front beam under a sniper in the block's lowest front cell, background: solid, it stopped the shots aimed
# down (match 06.11.2026: 76 of 83 rays on T602, 37 of 44 on T201). The sniper cannot go forward, its barrel would reach the door.
_V26_OPEN_BEAM = ("struts", [((-2945.11, 206.49), (-2846.18, 203.99), "backbracing")])
_V26_BLOCK_CFG = dict(_V_HIGH_CFG, **_V26_WIND_CFG)
_V26_BLOCK_CFG.update(rows=_V26_ROWS, large_top_min=-45, large_top_max=80,
                      hidden_box=[(-3400, -2945, -305, -175)], roof_weapon_cells=[(-3100, -305)],
                      support_cheapest=True, weapon_avoid=[],
                      woodspam=[{"wall_x": -2945, "layers": [-2905, -2865], "rows": [-45, 80, 205], "base": []},
                                _V_LOWER_FACE_WS, _V_MINE_ROW_WS],
                      footing=_V_FOOTING,
                      single_diagonal=True, crossbrace_keep=[(-3400, -2945, -175, 700)])

VANILLA2V6_VARIANTS = {
    # 2v6-1: sniper (-> AP sniper) on the deck, anti-air (machine gun -> minigun) in the nest's front cell, before the
    # woodspam, a second sniper in the third front cell; two mortars (-> heavy mortars) in a short storey on the wind
    # storey's roof (x -3300..-3100, -305..-370, door roof, door in front), the highest place (they reach T1-A's
    # reactor); at x -3500..-3300 and -3400..-3200 its back nodes came within 160 of the next fort up (neighbour)
    "snipers": {
        "title": "Two snipers -> AP snipers, anti-air in the nest, two mortars on top, turbines in a fortified storey (2v6)",
        "shape": _union(_V26_LOW, _box(-3300, -3100, -370, -305)),
        "tech_slots": {"upgrade": [((-3200, 600), (-3098, 602), 0.02)]},
        "cfg": dict(_V26_LOW_CFG, rows=[-370] + _V26_ROWS,
                    weapon_cells=[(-3100, 205, "sniper", 0.7), (-3100, 80, "machinegun", 0.7),
                                  (-3100, -45, "sniper", 0.28)],
                    roof_weapon_cells=[],
                    # 100 apart, each with a background roof (light_roof)
                    mortar_slots=[((-3300, -305), (-3200, -305), 0.5), ((-3200, -305), (-3100, -305), 0.5)]),
        "plan": [
            ("weapons", ["sniper"]),
            ("tech", ["workshop"]),
            ("eco", ["mine"]),
            _V26_LONG_BRACE,
            ("build", [(-2945, 205), (-2945, 80)]),
            ("aa", ["machinegun"]),
            ("eco", ["turbine"]),
            ("defence", ["sandbags", "sandbags"]),
            ("weapons", ["mortar", "mortar"]),
            ("struts", [((-3100, -305), (-3100, -370), "door")]),
            ("eco", ["mine", "mine"]),
            ("weapons", ["sniper"]),
            ("eco", ["turbine"]),
            ("tech", ["upgrade"]),
            ("eco", ["battery", "store"]),
            ("upgrades", ["sniper2"]),
            ("upgrades", ["mortar2", "mortar2"]),
            ("defence", ["woodspam"]),
            ("eco", ["turbine"]),
            ("upgrades", ["minigun"]),
            ("upgrades", ["sniper2"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2"]),
            ("eco", ["battery"]),
            ("upgrades", ["mine2", "mine2"]),
            ("defence", ["woodspam"]),
        ],
    },
    # 2v6-2: the cannon on top in Bastion's C1 (LinkT 0.18, second door at x -2895), 520 from the reactor: a lost cannon took
    # the reactor from 194 and 295 (the player, 06.11.2026), Bastion's reactor outlived C1's cannon. Only that row clears the
    # blast's 400, so the second heavy weapon is a 20mm in Bastion's B2. Every weapon in a front cell: behind a lane the
    # floor stopped the shots (match 06.11.2026: 0 cannon shots, the map needs about 18 degrees up and down). The anti-air
    # gun under cover one cell behind the cannon, at Bastion's A2 place it was refused (CS_UNSTABLE, 2 of 2 forts, match
    # 06.11.2026), the turbine storey below the cannon's, no door at its height.
    "cannons": {
        "title": "Sniper -> AP sniper and 20mm in the front cells, cannon on top away from the reactor, turbines in a fortified storey (2v6)",
        # The two lower weapons in the cell behind the prow, their doors on its front: rules.aim_window 8/11 and 6/13 at the block's
        # front (the floor runs on past them, T402 and T602 stopped on armour 39 of 52, 42 of 51 attempts, match 07.11.2026)
        "shape": _union(_box(-3400, -2945, -185, 205), _box(-3300, -2945, -315, -185), _V26_BACK, _box(-2945, -2845, -55, 205)),
        # The sniper one row up: in the row over the starting fort the prow stops shots aimed down (match 07.11.2026: T202 fired 0
        # of 86 attempts, its rays ended at x -2860). The 20mm takes that row, and its 139 from the reactor: 100 falling off with
        # distance, about 65 (Bastion's test: 57 from a 20mm at 240 and a cannon at 495), the reactor has 100
        "cfg": dict(_V26_BLOCK_CFG, rows=[-315, -185, -55, 75, 205, 308, 405, 503, 602, 700],
                    turbine_floor_y=-55, split_cell=[(-3100, -185)], sandbag_slots=[(0, "floor", 0.5), (0, "mid", 0.5)],
                    tower_connect={"base_y": 205, "storeys": 4, "skip_floors": (-185,)},
                    hidden_box=[(-3400, -2945, -185, -55), (-3300, -3100, -315, -185)], roof_weapon_cells=[], large_cells=[],
                    bg_roof_cells=[(-3300, -185), (-3200, -185)], crossbrace_keep=[(-3400, -2945, -185, 700)],
                    door_layer_floor="backbracing",
                    split_doors=True, door_layers=2, door_brace_front=True, door_layers_late=True, door_layer_reach=60,
                    door_split_skip=(-185,), door_layer_skip=[(-2945, -185), (-2895, -185)],
                    # under the row's door background bracing: armour there stops the shots aimed down from the row above
                    door_posts=[(-2845, -55, 75), (-2845, 75, 204)], door_aim_up=18, door_layer_tie=False,
                    door_aim_whole=("cannon20mm", "sniper", "sniper2"),
                    door_rest=[((-2845, -55, 75), "backbracing"), ((-2845, 75, 204), "backbracing")],
                    bg_diag_cells=[(-2945, 75)], bg_struts=[((-2945, 75), (-2845, 75)), ((-2945, -55), (-2845, -55)), ((-2945.11, 206.49), (-2846.18, 203.99))],
                    weapon_struts=[((-3093.19, 205.21), (-2945.11, 206.49), 0.85, "cannon20mm")],
                    # the prow's woodspam in the background: solid, its floor stops the 20mm's shots aimed down
                    woodspam=[{"wall_x": -2845, "layers": [-2805, -2765], "rows": [205, 310], "base": []},
                              _V_LOWER_FACE_WS, _V_MINE_ROW_WS],
                    weapon_cells=[(-3100, 75, "sniper", 0.7),
                                  (-3100, -185, "cannon", 0.18), (-3300, -185, "machinegun", 0.5)]),
        "plan": [
            ("eco", ["rebrace"]),
            ("tech", ["workshop"]),
            # the tech first, then the sniper while the munitions plant builds (90 s; it stands in the third storey, so
            # the two storeys below come with it), then the cannon (the player, 30.10.2026; with the sniper before the
            # munitions plant the sniper came at ~177 s, the munitions plant at ~257 s, the first cannon at ~350 s)
            ("tech", ["munitions"]),
            # the prow's cell before the sniper: its door stands on the cell's front (2v6-5, match 07.11.2026: door about 200 actions after the
            # sniper, T202 placed it 7 times in 141 s)
            ("build", [(-2945, 205), (-2945, 75)]),
            ("weapons", ["sniper"]),
            _V26_OPEN_BEAM,
            ("eco", ["mine", "battery"]),
            # the sandbags before the first turbine, else a player snipes it (the player, 06.11.2026)
            ("defence", ["sandbags", "sandbags"]),
            ("eco", ["turbine"]),
            ("weapons", ["cannon"]),
            # its second door; below it background bracing: an armour floor out here would stop shots aimed down
            ("struts", [((-2945, -185), (-2895, -185), "backbracing"), ((-2945, -315), (-2895, -315), "armour"),
                        ((-2895, -315), (-2895, -185), "door"), ((-2945, -315), (-2895, -185), "backbracing")]),
            ("build", [(-3300, -185, "machinegun")]),
            ("weapons", ["machinegun"]),
            ("eco", ["mine"]),
            # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
            ("defence", ["sell:machinegun", "woodspam:1", "woodspam:2"]),
            ("eco", ["turbine"]),
            ("eco", ["mine"]),
            ("tech", ["upgrade"]),
            ("eco", ["store", "battery"]),
            ("upgrades", ["sniper2"]),
            ("weapons", ["cannon20mm"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("defence", ["woodspam"]),
            ("eco", ["turbine"]),
            ("defence", ["woodspam"]),
        ],
    },
    # 2v6-3, rocket rush: three EMP rockets (-> rockets) one above the other in the front cells: the lower two in the prow cells
    # right behind their doors (the player, 07.11.2026: from the cell behind the prow they have no angle on the other forts, and the
    # prow's diagonal stood in the middle one's way, rules.aim_window 0 and 0; rays on their own fort, matches 06.11. and 07.11.),
    # that diagonal and the prow's roof in the background. No smoke launcher: it
    # needs a storey of its own row with a door roof (box ~127): the wind storey's row is the turbines'; the rockets then
    # fire without waiting for smoke (Fire.SmokeCover)
    "rockets": {
        "title": "Rocket rush: armoury, three EMP rockets one above the other, turbines in a fortified storey (2v6)",
        "shape": _V26_LOW,
        "tech_slots": _V26["rockets"]["tech_slots"],
        "roof_weapons": {"machinegun"},
        "cfg": dict(_V26_LOW_CFG,
                    # the lowest on the starting fort's front beam, a strut of its own: no grid cell stands on it
                    # 0.47: at 0.49 its body clears the door by exactly 10, on the long fort's nodes (about 1 apart) not at all
                    weapon_struts=[((-2945.11, 206.49), (-2846.18, 203.99), 0.47, "rocketemp")],
                    weapon_cells=[(-2945, 80, "rocketemp", 0.5), (-3100, -45, "rocketemp", 0.7)],
                    bg_diag_cells=[(-2945, 80)], bg_struts=[((-2945, -45), (-2845, -45))]),
        "plan": [
            ("tech", ["armoury"]),
            ("eco", ["mine"]),
            ("weapons", ["rocketemp", "rocketemp"]),
            # wind before the upgrade centre: with a line of fire the EMP rockets shoot (800 energy each), the centre's 3000 never
            # came together and nothing stood behind it to bring energy (match 07.11.2026: build stood at 188 of 342). The long
            # brace gone: the game always refuses it (CS_NODESTOOFAR), and while it waits in the rebuild queue the clock that
            # skips a stuck action stands still
            ("eco", ["turbine"]),
            # the sandbags right after the first turbine, else a player snipes it (the player, 06.11.2026)
            ("defence", ["sandbags", "sandbags"]),
            ("eco", ["turbine"]),
            ("tech", ["upgrade"]),
            ("upgrades", ["rocket", "rocket"]),
            ("eco", ["mine", "mine"]),
            ("weapons", ["rocketemp"]),
            ("upgrades", ["rocket"]),
            ("aa", ["machinegun"]),
            # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
            ("defence", ["sell:machinegun", "woodspam"]),
            ("eco", ["turbine"]),
            ("eco", ["battery", "store"]),
            ("upgrades", ["turbine2", "turbine2", "turbine2"]),
            ("eco", ["battery"]),
            ("upgrades", ["minigun"]),
            ("upgrades", ["mine2", "mine2"]),
            ("defence", ["woodspam"]),
        ],
    },
    # 2v6-4, sniper and laser rush: the laser in the prow cell on the starting fort's front beam, between the block's front
    # and the door (behind the deck's lane the floor stopped its shots: match 06.11.2026, 7 shots from 5 lasers, on the
    # higher forts the ray ended on its own floor; about 5 degrees down there, about 17 here, the map needs up to 18; the
    # laser has no blast, so the reactor below is safe) (factory on its proven slot, the upgrade centre one
    # strut behind the munitions slot: beside the factory their boxes overlapped; at LinkT 0.9, 34 clear of the
    # factory's box, so its own box stays out of the column x -3600..-3500 at the rock, where it hung in the open),
    # anti-air (machine gun -> minigun) in the front cell above it, the sniper (-> AP sniper) in the third front cell
    "laser": {
        "title": "Sniper and laser rush: laser at the deck's front door, anti-air and sniper above, fortified turbine storey, firebeam in front (2v6)",
        # the sniper to the deck above the laser, its door on the prow's front (12/12 at the block's front, third storey), the anti-air
        # gun in the third storey: it fires up, the door's place does not matter to it
        "shape": _union(_V26_BLOCK, _box(-2945, -2845, -45, 205)),
        "tech_slots": {"upgrade": [((-3500, 602), (-3400, 602), 0.9)]},
        "cfg": dict(_V26_BLOCK_CFG, large_cells=[],
                    weapon_cells=[(-2945, 205, "laser", 0.5), (-3100, 80, "sniper", 0.7), (-3100, -45, "machinegun", 0.7)],
                    door_layer_skip=[(-2845, 205), (-2795, 80), (-2795, 204), (-2845, 80)], door_layer_floor="backbracing",
                    door_posts=[(-2845, -45, 80), (-2795, 80, 204)],
                    door_rest=[((-2845, -45, 80), "backbracing"), ((-2795, 80, 204), "backbracing")],
                    bg_diag_cells=[(-2945, 80)], bg_struts=[((-2945, 80), (-2845, 80)), ((-2945, -45), (-2845, -45))],
                    roof_weapon_cells=[],
                    # the firebeam in front of the fort: a cell on the mine-row woodspam (x -2812..-2692, y ~497..602),
                    # its own row (602: the starting fort's machine gun stands at 505, the laser at 205); the mine row
                    # in one 120-wide layer so its top strut carries the firebeam (50 to each side of its LinkT point)
                    woodspam=[dict(_V26_BLOCK_CFG["woodspam"][0], rows=[-45, 80]), _V_LOWER_FACE_WS,
                              dict(_V_MINE_ROW_WS, layers=[-2692])],
                    weapon_struts=[((-2812, 602), (-2692, 602), 0.45, "firebeam")]),
        "plan": [
            # the workshop first (it sets the pace for factory and laser; match 30.10.2026: behind the sniper, which
            # needs two storeys under it, the workshop came at 75 s and the laser at ~320 s)
            ("tech", ["workshop"]),
            ("tech", ["factory"]),
            # the sniper while the factory builds (it stands in the third storey; the player, 30.10.2026: tech, then
            # sniper, then the main weapon; first in the plan it held the factory back to ~268 s, the laser to ~371 s)
            # the prow's cell before the sniper: its door stands on the cell's front (2v6-5, match 07.11.2026: door about 200 actions after the
            # sniper, T202 placed it 7 times in 141 s)
            ("build", [(-2945, 205), (-2945, 80)]),
            ("weapons", ["sniper"]),
            # the laser costs 1000 metal / 6000 energy, more than both caps (900 / 5000): a store and a battery first
            # (match 30.10.2026: with the battery after the laser the fort sat at 1200 / 5000 from 185 s to the end)
            ("eco", ["mine", "store", "battery"]),
            ("weapons", ["laser"]),
            # the second door; below it background bracing: a solid floor out here would stop shots aimed down again
            ("struts", [((-2845, 80), (-2795, 80), "backbracing"), ((-2846.18, 203.99), (-2795, 204), "backbracing"),
                        ((-2795, 80), (-2795, 204), "door"), ((-2845, 80), (-2795, 204), "backbracing")]),
            ("eco", ["turbine"]),
            ("defence", ["sandbags", "sandbags"]),
            ("eco", ["mine"]),
            ("eco", ["turbine"]),
            ("aa", ["machinegun"]),
            # the woodspam stands in the starting machine gun's line: no use any more, sold first (the player, 07.11.2026)
            ("defence", ["sell:machinegun", "woodspam:1", "woodspam:2"]),
            ("eco", ["mine"]),
            ("tech", ["upgrade"]),
            ("eco", ["battery"]),
            ("upgrades", ["sniper2"]),
            ("upgrades", ["turbine2", "turbine2"]),
            ("defence", ["woodspam"]),
            ("upgrades", ["minigun"]),
            ("eco", ["turbine", "battery"]),
            ("defence", ["woodspam"]),
            # last (the player's choice, 30.10.2026): the firebeam's cell on the mine-row woodspam, a door in front (the
            # AI opens it to fire), a wooden roof, a background diagonal; then the firebeam (the laser's factory). It
            # hangs over the slope in front, which takes no foundations (physics.py 0.50 -> 0.67, the front sags 112
            # instead of 92): if the game refuses it on that strut, the AI gives up after 120 s with nothing behind it
            ("struts", [((-2692, 602), (-2692, 497), "door"), ((-2812, 505), (-2692, 497), "bracing"),
                        ((-2812, 602), (-2692, 497), "backbracing")]),
            ("weapons", ["firebeam"]),
        ],
    },
}

# 2v6-5: Bastion (Vanilla-8) on the 2v6 map (the player, 06.11.2026). What the map does not allow is left out or moved:
#  - x -3500 above y -55: (-3500,-185) stands 147 and (-3500,-315) 93 from the next fort up (neighbour clear 160). So no
#    socket A1 behind the mortars, A2 in front of them takes its triggers too;
#  - modules turbine4, turbine4up: at x -3465 the cliff leaves no wind (0 % / 45 %, rules.wind_rays with the map's terrain);
#    the plan's three stay at 0 % / 54-72 %, as in the other 2v6 plans;
#  - module turbine5: its nodes at x -3590 are 10 from the rock (rock_clear 15);
#  - socket D1 with modules heavy5 and mortars_off: its storey needs nodes at y -438, over the ceiling -400.
def _v26_bastion():
    v = dict(VANILLA_VARIANTS["bastion"])
    v["title"] = "Bastion on the 2v6 map: sockets at the front doors, turbine storey, mortar nest on top, one anti-air socket"
    # the back block to x -3500 as on the map's other plans: T202 was refused the node (-3600,602) (CS_OBSTRUCTION, the rock behind
    # (5900,-1900); match 07.11.2026), stood at build 219-226 of 363 for 470 s with no heavy weapon
    # the two lower sockets stand in the cell behind the prow, their doors on its front, as on 2v6-2 (rules.aim_window at the block's
    # front: sniper 5/19, 20mm 6/19, the map asks 18/18)
    v["shape"] = _union(_V26_BACK, _box(-3500, -2945, -55, 205), _box(-3400, -2945, -315, -55), _box(-2945, -2845, -55, 205))
    # the second box: the mortar storey's posts, background as on Vanilla-8. Foreground, the post at x -3300 stood right in
    # front of M1 and took its shots (the player and T302's rays, match 06.11.2026)
    v["cfg"] = dict(v["cfg"], hidden_box=[(-3400, -2945, -185, -55), (-3400, -3100, -315, -185)], bg_roof_cells=[(-3200, -185)],
                    door_layer_floor="backbracing",
                    weapon_cells=[w for w in v["cfg"]["weapon_cells"] if w[0] != -3500])
    v["plan"] = [(step, [i for i in items if i != (-3500, -185, "machinegun")]) if step == "build" else (step, items)
                 for step, items in v["plan"]]
    # into the struts step after the sniper: the modules' "after" counts plan steps, a new step would shift them all
    k = v["plan"].index(("weapons", ["sniper"])) + 1
    assert v["plan"][k][0] == "struts"
    v["plan"][k] = ("struts", list(v["plan"][k][1]) + _V26_OPEN_BEAM[1])
    # B1 and B2 change rows: the sniper one row up, see 2v6-2. A socket's name stays with its job
    swap = {(-3100, 205, "sniper"): (-3100, 75, "sniper"), (-3100, 75, "cannon20mm"): (-3100, 205, "cannon20mm")}
    v["plan"] = [(step, [swap.get(i, i) for i in items]) if step == "build" else (step, items) for step, items in v["plan"]]
    # the prow's cell before the sniper, in the same step (modules count steps): its door stands on the cell's front (match 07.11.2026:
    # door about 200 actions after the sniper, T202 placed it 7 times in 141 s)
    k = v["plan"].index(("build", [(-3100, 75, "sniper")]))
    v["plan"][k] = ("build", [(-2945, 205), (-2945, 75), (-3100, 75, "sniper")])
    cells = [w for w in v["cfg"]["weapon_cells"] if not (w[0] == -3100 and w[1] in (205, 75))]
    v["cfg"] = dict(v["cfg"], weapon_cells=[(-3100, 75, "sniper", 0.7)] + cells,
                    weapon_struts=[((-3093.19, 205.21), (-2945.11, 206.49), 0.85, "cannon20mm")],
                    no_connect=[], door_aim_up=18, door_layer_tie=False, door_aim_whole=("cannon20mm", "sniper", "sniper2"),
                    door_posts=[(-2845, -55, 75), (-2845, 75, 204)],
                    door_rest=[((-2845, -55, 75), "backbracing"), ((-2845, 75, 204), "backbracing")],
                    bg_diag_cells=list(v["cfg"].get("bg_diag_cells", [])) + [(-2945, 75)],
                    bg_struts=list(v["cfg"].get("bg_struts", [])) + [((-2945, 75), (-2845, 75)), ((-2945, -55), (-2845, -55)),
                                                                     ((-2945.11, 206.49), (-2846.18, 203.99))],
                    woodspam=[{"wall_x": -2845, "layers": [-2805, -2765], "rows": [205, 310], "base": []},
                              _V_LOWER_FACE_WS, _V_MINE_ROW_WS])
    v["sockets"] = [dict(s, cell=(-3100, {"B1": 75, "B2": 205}[s["name"]])) if s["name"] in ("B1", "B2") else s for s in v["sockets"]]
    v["sockets"] = [s for s in v["sockets"] if s["name"] not in ("A1", "D1")]
    aa = next(m for m in v["modules"] if m["name"] == "antiair")
    mods = []
    for m in v["modules"]:
        if m["name"] in ("antiair", "turbine4", "turbine4up", "turbine5", "heavy5", "mortars_off"):
            continue
        if m["name"] == "antiair_front":
            m = dict(m, trigger=aa["trigger"])
        if m["name"] == "heavy2":           # B2 now in the row over the starting fort, forward
            m = dict(m, plan=[("device_on", [((-3093.19, 205.21), (-2945.11, 206.49), 0.85, "cannon20mm")])])
        # no buzzsaw: B2 fires through the prow cell here, whose background diagonal stands in its blades' way
        if m["name"] == "buzzsaw":
            continue
        if m["name"] == "heavy1":           # C1's outer door on a background floor: armour stops the shots aimed down
            m = dict(m, plan=[(st, [(a_, b_, "backbracing") if (a_, b_, k_) == ((-2945, -185), (-2895, -185), "armour") else (a_, b_, k_)
                                    for a_, b_, k_ in items]) if st == "struts" else (st, items) for st, items in m["plan"]])
        if m["name"] == "turbine2c":        # this map's third turbine stands on the storey's free cell, x -3500 is too near the rock
            m = dict(m, plan=[("device_on", [((-3300, -55), (-3200, -55), 0.35, "turbine2")])])
        mods.append(m)
    v["modules"] = mods
    return v
VANILLA2V6_VARIANTS["bastion"] = _v26_bastion()


# Bastion's opening for the other Vanilla-fort plans (the player, 07.11.2026), the long versions by conversion:
#  - the front strip, in place of rebrace_after_mine: that swapped the INNER armour, the strip the outer. Both would leave a storey
#    with no armour, and a buzzsaw fells it (the player, 05.11.2026). It pays about the same, on demand;
#  - the second and third hub after the first plant: much stiffer upwards (Bastion, the player 04.11.2026). The steps go in
#    after the plan's first tech step; modules count plan steps, so their "after" moves with them.
_V_FRONT_STRIP = [((-2844.7, 309.73), (-2892.17, 411.07)), ((-2846.18, 203.99), (-2844.7, 309.73))]


def _bastion_opening(v):
    k = next(n for n, s in enumerate(v["plan"]) if s[0] == "tech") + 1
    hubs = [("struts", _V8_HUB2), ("struts", _V8_HUB3)]
    # a plan starting with the armoury has no back column yet: the third hub's two struts to it wait for the plan's end
    late = [] if v["plan"][k - 1][1] != ["armoury"] else [("struts", [q for q in _V8_HUB3 if q[1] in ((-3200.0, 503.0), (-3200.0, 405.0))])]
    if late:
        hubs = [hubs[0], ("struts", [q for q in _V8_HUB3 if q not in late[0][1]])]
    v["plan"] = v["plan"][:k] + hubs + v["plan"][k:] + late
    v["front_strip"] = _V_FRONT_STRIP
    v["cfg"] = dict(v["cfg"], rebrace_after_mine=[])
    if v.get("modules"):
        v["modules"] = [dict(m, after=m["after"] + len(hubs)) if isinstance(m.get("after"), int) and m["after"] >= k else m
                        for m in v["modules"]]


for _vs, _names in ((VANILLA_VARIANTS, ("kanone20mm", "rockets", "modular")), (VANILLA2V6_VARIANTS, ("cannons", "rockets", "laser"))):
    for _n in _names:
        _bastion_opening(_vs[_n])

# Removed 06.11.2026 (the player): Vanilla-2 and its 2v6 version. Their definitions stay, the others are built from them;
# None keeps the numbers and seeds of the plans after them
VANILLA_VARIANTS["artillerie"] = None
VANILLA2V6_VARIANTS["snipers"] = None


# ----------------------------------------------------------------------------- Generator


def clear_fire_lines(actions, extra=(), cautious=True):
    """Plan lines with every strut that would block a weapon (rules.fire_blockers: built after the weapon, or
    outside the game's recession box and the weapon's body) turned into background bracing; armour becomes a door.
    extra: lines appended for the check only (module weapons)."""
    for _ in range(5):
        acts = parse_lines(list(actions) + list(extra))
        pos, links, devices, _g = rules.build_state(acts)
        fix = {}
        for name, ia, ib, t, pair, kd in devices:
            if ia in pos and ib in pos:
                p = rules._point(pos, ia, ib, t)
                for m, a, b, k, pr, dist in rules.fire_blockers(links, pos, name, p, kd, cautious=cautious):
                    if name in rules.BG_BLOCKED and m in ("bracing", "backbracing"):
                        # a buzzsaw's blades hit background bracing too: only a door (opened to fire) clears its line;
                        # a strut too short for a door stays and rules.py reports it
                        if math.dist(a, b) >= DOOR_MIN:
                            fix[pr] = "door"
                    else:
                        fix[pr] = "door" if m == "armour" else "backbracing"
        if not fix:
            break
        out = []
        for line in actions:
            ids = re.findall(r"OriginalNode[AB]Id = (\d+)", line)
            if ("CREATE_LINK" in line or "CREATE_NODE" in line) and len(ids) == 2:
                m = fix.get(frozenset(int(x) for x in ids))
                if m:
                    line = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "%s"' % m, line)
            out.append(line)
        actions = out
    return actions

class Plan:
    def __init__(self, cfg, terrain, base_pos, seed):
        self.cfg = cfg
        self.t = terrain
        self.rng = random.Random(seed)
        self.orig = {k: v for k, v in base_pos.items() if k < 10000}
        self.nodes = {}        # (i,j) -> (id, pos, kind) kind: orig/new/found
        self.next_id = 10000
        self.built_nodes = set(self.orig)
        self.depth = {}        # node id -> chain depth (node creations since an anchor; see chain())
        self.links = {}        # frozenset(idA,idB) -> material (last set)
        self.actions = []
        self.pos = dict(self.orig)
        self.devices = {}      # cell -> device
        self.placed = []       # (device, a, b, t)
        self.problems = []
        self.tech_done = set()
        self.slot_cells = {}   # cell -> device it was built for, by a "build" step (a module places it)

    # --- Grid
    def colx(self, i, j):
        """x of grid column i in node row j: maps can use other column positions from upper_y upwards
        (cols_upper), e.g. to match the posts of the starting fort's roof."""
        up = self.cfg.get("cols_upper")
        if up and self.cfg["rows"][j] <= self.cfg["upper_y"]:
            return up[i]
        return self.cfg["cols"][i]

    def cell_x(self, c):
        """x range of cell c (columns of its bottom row)."""
        return self.colx(c[0], c[1] + 1), self.colx(c[0] + 1, c[1] + 1)

    def build_lattice(self):
        cols, rows = self.cfg["cols"], self.cfg["rows"]
        for i in range(len(cols)):
            for j, y in enumerate(rows):
                x = self.colx(i, j)
                p = (x, y)
                best = min(self.orig.items(), key=lambda kv: math.dist(kv[1], p))
                if math.dist(best[1], p) <= self.cfg["snap"]:
                    self.nodes[(i, j)] = (best[0], best[1], "orig")
                    continue
                surf, d = self.t.nearest_surface(p)
                if self.t.inside(p) or d < self.cfg.get("rock_clear", 12):
                    if d <= self.cfg["ground_snap"]:
                        q = (round(surf[0], 2), round(surf[1], 2))
                        self.nodes[(i, j)] = (None, q, "found")
                    continue
                self.nodes[(i, j)] = (None, p, "new")

    def node(self, ij):
        n = self.nodes.get(ij)
        if n is None:
            return None
        nid, p, kind = n
        if nid is None:
            nid = self.next_id
            self.next_id += 1
            self.nodes[ij] = (nid, p, kind)
            self.pos[nid] = p
        return self.nodes[ij]

    def cell_ok(self, i, j):
        corners = [(i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)]
        if any(c not in self.nodes for c in corners):
            return False
        ps = [self.nodes[c][1] for c in corners]
        edges = [(ps[0], ps[1]), (ps[2], ps[3]), (ps[0], ps[2]), (ps[1], ps[3]), (ps[0], ps[3])]
        for a, b in edges:
            L = math.dist(a, b)
            if L > MAX_LINK or L < MIN_LINK or not self.t.segment_clear(a, b):
                return False
        return True

    def select_cells(self, shape):
        cols, rows = self.cfg["cols"], self.cfg["rows"]
        self.cells = set()
        self.orig_cells = set()
        self.connectors = set()
        self.keep_cells = set()
        for i in range(len(cols) - 1):
            for j in range(len(rows) - 1):
                x0, x1 = self.cell_x((i, j))
                cx, cy = (x0 + x1) / 2, (rows[j] + rows[j + 1]) / 2
                if any(kx0 <= cx <= kx1 and ky0 <= cy <= ky1 for kx0, kx1, ky0, ky1 in self.cfg.get("keepout", [])):
                    self.keep_cells.add((i, j))
        for i in range(len(cols) - 1):
            for j in range(len(rows) - 1):
                if not self.cell_ok(i, j):
                    continue
                corners = [(i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)]
                if all(self.nodes[c][2] == "orig" for c in corners):
                    self.orig_cells.add((i, j))
                    continue
                if (i, j) in self.keep_cells:
                    continue
                (x0, x1), y0, y1 = self.cell_x((i, j)), rows[j], rows[j + 1]
                if shape(x0, y0, x1, y1):
                    self.cells.add((i, j))
                elif sum(self.nodes[c][2] == "orig" for c in corners) >= 1 and not any(
                        kx0 <= (x0 + x1) / 2 <= kx1 and ky0 <= (y0 + y1) / 2 <= ky1
                        for kx0, kx1, ky0, ky1 in self.cfg.get("no_connect", [])):
                    # no_connect [(x0, x1, y0, y1)]: no connecting cell there (Bastion: nothing in front of a front door)
                    self.connectors.add((i, j))
        # connecting cells only if they border a shape cell
        def neigh(c):
            i, j = c
            return ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))
        self.cells |= {c for c in self.connectors if any(n in self.cells for n in neigh(c))}
        if self.cfg.get("require_support"):
            self.filter_supported()
        # keep only cells connected to the starting fort via edges
        # start points: cells of the starting fort and all cells with an original node as a corner
        reach = set(self.orig_cells) | {c for c in self.cells
                                         if any(self.nodes[x][2] == "orig" for x in
                                                ((c[0], c[1]), (c[0] + 1, c[1]), (c[0], c[1] + 1), (c[0] + 1, c[1] + 1)))}
        frontier = list(reach)
        while frontier:
            c = frontier.pop()
            for n in neigh(c):
                if n in self.cells and n not in reach:
                    reach.add(n)
                    frontier.append(n)
        dropped = self.cells - reach
        self.cells &= reach
        if dropped:
            self.problems.append("%d cells without connection to the starting fort omitted" % len(dropped))
        self.all_cells = self.cells | self.orig_cells

    def filter_supported(self):
        """Drop cells that would hang in the air (e.g. beyond a cliff edge).
        A node is held if it is an original node, a foundation, or the top corner of a supported cell.
        A cell is supported if both bottom corners are held, or if it lies in a horizontal run of
        at most max_bridge cells whose outer bottom corners are held (a truss over a gap)."""
        # held node -> cell that holds it up (None: original node or foundation, always there);
        # self.deps[c] = cells that must be built before c, so that c never hangs in the air
        # while the fort is being built (build_cell builds them first)
        held = {ij: None for ij, n in self.nodes.items() if n[2] in ("orig", "found")}
        sup = set(self.orig_cells)
        for i, j in sup:
            held.setdefault((i, j), None)
            held.setdefault((i + 1, j), None)
        via = {}       # supported cell -> the held nodes it rests on

        def hold_top(c):
            held.setdefault((c[0], c[1]), c)
            held.setdefault((c[0] + 1, c[1]), c)

        max_bridge = self.cfg.get("max_bridge", 3)
        changed = True
        while changed:
            changed = False
            for c in sorted(self.cells - sup, key=lambda c: -c[1]):
                i, j = c
                if (i, j + 1) in held and (i + 1, j + 1) in held:
                    sup.add(c)
                    via[c] = [(i, j + 1), (i + 1, j + 1)]
                    hold_top(c)
                    changed = True
            # bridges: runs of unsupported cells in one row, held at both outer ends
            for c in sorted(self.cells - sup):
                i, j = c
                if (i, j + 1) not in held or (i - 1, j) in self.cells - sup:
                    continue
                run = [c]
                while len(run) <= max_bridge and (run[-1][0] + 1, j) in self.cells - sup:
                    run.append((run[-1][0] + 1, j))
                for k in range(len(run)):
                    if k < max_bridge and (run[k][0] + 1, j + 1) in held:
                        ends = [(i, j + 1), (run[k][0] + 1, j + 1)]
                        for x in run[:k + 1]:
                            sup.add(x)
                            via[x] = ends
                            hold_top(x)
                        changed = True
                        break
        # dependencies: each resting node is held by the shallowest supported cell below it
        # (fewest cells to build first), so devices up top do not wait for the whole back column
        # support_cheapest: by the fewest cells that must be built first (the whole chain below), not the
        # shallowest chain; on Vanilla the column right behind the starting fort hangs on its back posts, while
        # the shallowest choice led from column to column through the whole back block
        cheapest = self.cfg.get("support_cheapest")
        depth, best, closure = {}, {}, {}
        for c in sorted(via, key=lambda c: -c[1]):
            for n in via[c]:
                if n not in best:
                    hs = [h for h in ((n[0] - 1, n[1]), n) if h in depth]
                    key = (lambda h: len(closure[h])) if cheapest else (lambda h: depth[h])
                    best[n] = None if held.get(n, 0) is None or not hs else min(hs, key=key)
            depth[c] = 1 + max([depth[best[n]] if best[n] else 0 for n in via[c]])
            closure[c] = {c}.union(*[closure[best[n]] for n in via[c] if best[n]])
        self.deps = {c: {best[n] for n in via[c]} - {None} for c in via}
        self.depth = depth
        dropped = self.cells - sup
        if dropped:
            self.cells -= dropped
            self.problems.append("%d unsupported cells omitted: %s" % (len(dropped), sorted(dropped)))

    def connect_tower(self):
        """tower_connect: a tower cell (floor at or above base_y) in storey k (1 = lowest) also depends on every
        tower cell in storeys 1..max(n, k - n), so both parts of the tower are joined over n storeys before
        anything higher is built, and never rise more than n storeys above the joined part."""
        tc = self.cfg.get("tower_connect")
        if not tc:
            return
        rows, n = self.cfg["rows"], tc["storeys"]
        # skip_floors: storeys left out (e.g. the hidden turbine cage on the tower roof: it rests on the top storey
        # only, which is joined already, and would otherwise wait for one more storey over the full width)
        tower = [c for c in self.cells if rows[c[1] + 1] <= tc["base_y"] and rows[c[1] + 1] not in tc.get("skip_floors", ())]
        floors = sorted({rows[c[1] + 1] for c in tower}, reverse=True)       # lowest storey first
        storey = {c: floors.index(rows[c[1] + 1]) + 1 for c in tower}
        for c in tower:
            k = storey[c]
            if k > n:
                below = {d for d in tower if storey[d] <= max(n, k - n)}
                self.deps[c] = self.deps.get(c, set()) | below

    # --- Cell properties
    def is_front(self, c):
        n = (c[0] + 1, c[1])
        return n not in self.all_cells and n not in self.keep_cells

    def cell_w(self, c):
        return abs(self.nodes[(c[0] + 1, c[1] + 1)][1][0] - self.nodes[(c[0], c[1] + 1)][1][0])

    def cell_h(self, c):
        return self.cfg["rows"][c[1] + 1] - self.cfg["rows"][c[1]]

    def is_top(self, c):
        return (c[0], c[1] - 1) not in self.all_cells

    def near_reactor(self, c):
        rows = self.cfg["rows"]
        x0, x1 = self.cell_x(c)
        cx = (x0 + x1) / 2
        cy = (rows[c[1]] + rows[c[1] + 1]) / 2
        return math.dist((cx, cy), self.cfg["reactor"]) < 120

    # --- Actions
    def _fmt(self, p):
        return "x = %.2f, y = %.2f" % (p[0], p[1])

    def chain(self, nid):
        """Chain depth of a built node: node creations since an anchor (a starting fort node, or a foundation on
        the ground, which the game places at its absolute position). The game places every other new node at
        the CURRENT position of its source node plus the planned offset (GetAdjustedNodePosition), so a lean
        anywhere in the chain is copied into the new node (test match: a stepped tower, built sideways from
        a leaning back column through chains of up to 17 nodes, ended ~100 forward and squeezed its cannon
        cells to 55-65 % of their width)."""
        return self.depth.get(nid, 0)

    def note_node(self, src_id, nid, kind):
        self.depth[nid] = 0 if kind == "found" else self.chain(src_id) + 1

    def ensure_node(self, ij, via_material="bracing"):
        """Build node ij (if necessary) from an already built neighbour: the one with the shortest chain to an
        anchor, then the node directly below (a vertical post), then the nearest."""
        nid, p, kind = self.node(ij)
        if nid in self.built_nodes:
            return nid
        i, j = ij
        cand = []
        for di, dj in ((-1, 0), (1, 0), (0, 1), (0, -1), (-1, 1), (1, 1), (-1, -1), (1, -1)):
            n = self.nodes.get((i + di, j + dj))
            if n and n[0] in self.built_nodes:
                d = math.dist(n[1], p)
                if MIN_LINK <= d <= MAX_LINK and self.t.segment_clear(n[1], p):
                    cand.append((d, (i + di, j + dj), (di, dj)))
        if not cand:
            return None
        if kind == "found":
            # build the foundation from above/diagonally, not sideways along the ground
            if self.cfg.get("found_from_below"):
                # from the storey below first, then diagonally from above, straight down last
                cand = [c for c in cand if c[0] <= MAX_NEW_NODE]
                if not cand:
                    return None
                cand.sort(key=lambda dc: (dc[2][1] != 1, dc[2] == (0, -1), dc[1][1] == j, dc[0]))
            else:
                cand.sort(key=lambda dc: (dc[1][1] == j, dc[0]))
        else:
            if self.cfg.get("no_build_from_found"):
                cand = [c for c in cand if self.nodes[c[1]][2] != "found"] or cand
            near = [c for c in cand if c[0] <= MAX_NEW_NODE]    # a new node at most 150 from its source
            if not near:
                return None             # the caller builds a neighbouring cell first
            cand = sorted(near, key=lambda dc: (self.chain(self.nodes[dc[1]][0]), dc[2] != (0, 1), dc[0]))
        src = self.nodes[cand[0][1]]
        e = self.split_of(cand[0][1], ij) if self.cfg.get("split_edges") else None
        if e is not None:
            # built along a split edge: through its mid node, each half in its own material
            key = self.split_mid(e)
            mats = e.get("materials", {})
            from_a = self.node_at(e["a"]) == cand[0][1]
            m_src = mats.get("a" if from_a else "b", via_material)
            m_new = mats.get("b" if from_a else "a", via_material)
            mid = self.nodes[key]
            if mid[0] not in self.built_nodes:
                self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                                    % (src[0], self._fmt(src[1]), mid[0], self._fmt(mid[1]), m_src))
                self.built_nodes.add(mid[0])
                self.note_node(src[0], mid[0], "new")
                self.links[frozenset((src[0], mid[0]))] = m_src
            src, via_material = mid, m_new
        self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                            % (src[0], self._fmt(src[1]), nid, self._fmt(p), via_material))
        self.built_nodes.add(nid)
        self.note_node(src[0], nid, kind)
        self.links[frozenset((src[0], nid))] = via_material
        return nid

    # a strut placed this few actions ago is probably still under construction in the game; changing its material
    # then has no effect (test match 24.10.2026: doors in front of a 20mm, planned right after their post, came only
    # with the AI's final pass 200 s later, and blocked the cannon's line of fire until then), so the action that
    # places the strut gets the final material instead of a second action that swaps it
    SWAP_WINDOW = 20

    def split_edge(self, a_ij, b_ij, material):
        """split_edges: [{"a", "b", "mid", "braces", "materials"}] (positions): the strut a-b is built in two halves
        through a node at mid, braced by struts from mid to the given (point, material) pairs, since a node held
        only by two struts in line would hinge; one device fits on each half (the game allows one device per strut).
        "materials" {"a": ..., "b": ...} gives the halves a-mid and mid-b their own material (e.g. a short door
        only where a weapon fires through, armour on the rest). Returns True if a_ij-b_ij is such an edge."""
        e = self.split_of(a_ij, b_ij)
        if e is None:
            return False
        key = self.split_mid(e)
        mats = e.get("materials", {})
        ma, mb = mats.get("a", material), mats.get("b", material)
        ka, kb = self.node_at(e["a"]), self.node_at(e["b"])
        nid = self.nodes[key][0]
        if nid not in self.built_nodes:
            src, m = (ka, ma) if self.nodes[ka][0] in self.built_nodes else (kb, mb)
            self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                                % (self.nodes[src][0], self._fmt(self.nodes[src][1]), nid, self._fmt(self.nodes[key][1]), m))
            self.built_nodes.add(nid)
            self.note_node(self.nodes[src][0], nid, "new")
            self.links[frozenset((self.nodes[src][0], nid))] = m
        if self.nodes[ka][0] in self.built_nodes:
            self.link(ka, key, ma)
        if self.nodes[kb][0] in self.built_nodes:
            self.link(key, kb, mb)
        for q, m in e.get("braces", []):
            if self.node_at(q) and self.nodes[self.node_at(q)][0] in self.built_nodes:
                self.link(key, self.node_at(q), m)
        return True

    def split_of(self, a_ij, b_ij):
        """The split_edges entry for the edge a_ij-b_ij, or None."""
        for e in self.cfg.get("split_edges", []):
            if {self.node_at(e["a"]), self.node_at(e["b"])} == {a_ij, b_ij}:
                return e
        return None

    def split_mid(self, e):
        key = ("split",) + tuple(e["mid"])
        if key not in self.nodes:
            self.nodes[key] = (None, tuple(e["mid"]), "new")
        self.node(key)
        return key

    def link(self, a_ij, b_ij, material):
        if self.cfg.get("split_edges") and self.split_edge(a_ij, b_ij, material):
            return
        a, b = self.nodes[a_ij], self.nodes[b_ij]
        key = frozenset((a[0], b[0]))
        if self.links.get(key) == material:
            return
        if key in self.links:
            ids = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
            # a module never rewrites the plan's actions (action_floor: the first action of the module)
            for k in range(len(self.actions) - 1, max(getattr(self, "action_floor", 0) - 1, len(self.actions) - 1 - self.SWAP_WINDOW), -1):
                act = self.actions[k]
                m = ids.search(act)
                if m and ("CREATE_NODE" in act or "CREATE_LINK" in act) and {int(m.group(1)), int(m.group(2))} == set(key):
                    self.actions[k] = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "%s"' % material, act)
                    self.links[key] = material
                    return
        self.actions.append('{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "%s" },'
                            % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), material))
        self.links[key] = material

    def spans_right(self, c):
        """True if a large device extends over the right edge of c into the neighbouring cell."""
        a, b = self.devices.get(c) or "", self.devices.get((c[0] + 1, c[1])) or ""
        if self.cfg.get("large_rear_solid") and (a in LARGE or b in LARGE):
            return False            # the weapon's body stays inside its own cell (large_t)
        if a.rstrip("+") in TECH or b.rstrip("+") in TECH:
            # a tech device's box (cover_tech): its cells' "+" marks also stand for occupied, not reached (the upgrade
            # centre at LinkT 0.02 on 2v6 turned the starting fort's back post 45-48 into background bracing, which
            # broke under the load in physics.py)
            box = self.__dict__.get("tech_box", {})
            return box.get(c) is not None and box.get(c) == box.get((c[0] + 1, c[1]))
        return bool(a and b) and (a + "+" == b or b + "+" == a)

    def prereq(self, dev):
        """Tech a device needs; maps can override PREREQ (e.g. weapon_pack: cannon <- munitions)."""
        p = self.cfg.get("prereq", {})
        return p[dev] if dev in p else PREREQ.get(dev)

    def in_turbine_row(self, c):
        """Cell in the turbine gallery storey: only background bracing inside (open for the wind)."""
        return self.cfg.get("turbine_row_open") and self.cfg["rows"][c[1] + 1] in self.turbine_floors()

    def weapon_in_front(self, where):
        """Another placed weapon stands ahead of the device at where = (A, B, LinkT) in its row (rules.ROW_TOL), towards
        the enemy (+x: plans are written for team 1)."""
        a, b, t = where
        x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        for (d, pa, pb, pt, c) in self.placed:
            if c is None or d not in DIRECT_WEAPONS | LOBBED_WEAPONS:
                continue
            px, py = pa[0] + pt * (pb[0] - pa[0]), pa[1] + pt * (pb[1] - pa[1])
            if abs(py - y) < rules.ROW_TOL and px > x + 1:
                return True
        return False

    def turbine_floors(self):
        """turbine_floor_y: one floor height or a list of them (stacked galleries, filled in that order)."""
        y = self.cfg.get("turbine_floor_y")
        return [] if y is None else list(y) if isinstance(y, (list, tuple)) else [y]

    def split_cells(self):
        """split_cell: one (left x, top y) or a list of them, in the order sandbag_slots refers to them."""
        sc = self.cfg.get("split_cell")
        return [] if not sc else ([sc] if isinstance(sc[0], (int, float)) else list(sc))

    def split_index(self, c):
        return next((k for k, (x0, top) in enumerate(self.split_cells())
                     if abs(self.cell_x(c)[0] - x0) < 2 and self.cfg["rows"][c[1]] == top), None)

    def is_split(self, c):
        """Cell split at half height for two stacked sandbags (in front of a turbine row or a mortar nest)."""
        return self.split_index(c) is not None

    def build_split_cell(self, c):
        """Cell with a background-bracing strut at half height: both side edges in two halves,
        no full-height posts, so two sandbags fit into the height of one turbine (like big vanilla forts)."""
        i, j = c
        tl, tr, bl, br = (i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)
        mids = []
        for top, bot, key in ((tl, bl, ("mid", i, j)), (tr, br, ("mid", i + 1, j))):
            if key not in self.nodes:
                pt, pb = self.nodes[top][1], self.nodes[bot][1]
                self.nodes[key] = (None, (round((pt[0] + pb[0]) / 2, 2), round((pt[1] + pb[1]) / 2, 2)), "new")
            nid, p, _ = self.node(key)
            if nid not in self.built_nodes:
                src = self.nodes[top]
                self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "backbracing" },'
                                    % (src[0], self._fmt(src[1]), nid, self._fmt(p)))
                self.built_nodes.add(nid)
                self.note_node(src[0], nid, "new")
                self.links[frozenset((src[0], nid))] = "backbracing"
            self.link(key, bot, "backbracing")
            mids.append(key)
        self.link(bl, br, "bracing")
        self.link(mids[0], mids[1], "bracing")   # background bracing cannot carry devices (SupportsDevices = false)
        self.link(tl, tr, self.edge_material(c, "top"))
        self.link(tl, mids[1], "backbracing")
        self.link(mids[0], br, "backbracing")
        self.split_slots[c] = {"mid": (mids[0], mids[1]), "floor": (bl, br)}

    def edge_material(self, c, edge):
        """Material for a cell edge: front/roof armoured, doors in front of weapons."""
        dev = self.devices.get(c)
        if edge == "right" and self.in_turbine_row(c):
            return "backbracing"       # wind must blow through the whole turbine row
        if edge == "right" and self.spans_right(c):
            return "backbracing"
        if edge == "right" and dev == "sandbags":
            return "bracing"
        if edge == "right" and self.is_front(c):
            # a lobbed weapon in a front cell: a door in front as well as over it (its shells leave forward and up;
            # Vanilla-8 test 2, 03.11.2026: behind an armour front 28 of 34 mortar shots were declined)
            if dev in LOBBED_WEAPONS and self.cfg.get("lobbed_front_door"):
                return "door"
            return "door" if dev in DIRECT_WEAPONS or dev == "lane" else "armour"
        if edge == "top" and c in self.door_roof_cells():
            return "door"
        if edge == "top" and c in self.door_roof_cells("bg_roof_cells"):
            return "backbracing"
        if edge == "top" and self.is_top(c) and self.cfg.get("light_roof"):
            # no metal roof (heavy, guide "How to be a PRO at Vanilla Forts"). Over mortars background bracing: a door
            # roof is a waste of metal, the shells pass (the player, 06.11.2026); a door only over the smoke launcher
            return "backbracing" if dev in ("mortar", "mortar2") else "door" if dev in LOBBED_WEAPONS else "bracing"
        if edge == "top" and self.is_top(c) and self.variant.get("armour_roof"):
            if dev in LOBBED_WEAPONS:
                return "door"
            if self.roof_device.get(c):
                return "bracing"
            return "armour"
        return "bracing"

    def bg_struts(self):
        """bg_struts [((x, y), (x, y))]: these struts become background bracing (a later module's device stands in
        front of them; Vanilla-8's munitions plant over the floor strut at y 503)."""
        import re
        pts_re = re.compile(r"x = (-?[\d.]+), y = (-?[\d.]+)")
        want = self.cfg.get("bg_struts", [])
        if not want:
            return
        out = []
        for line in self.actions:
            pts = [(float(a), float(b)) for a, b in pts_re.findall(line)]
            if ("CREATE_LINK" in line or "CREATE_NODE" in line) and len(pts) >= 2 and any(
                    {tuple(round(v) for v in pts[0]), tuple(round(v) for v in pts[1])} in ({p_, q_}, {q_, p_})
                    or (math.dist(pts[0], p_) < 3 and math.dist(pts[1], q_) < 3) or (math.dist(pts[0], q_) < 3 and math.dist(pts[1], p_) < 3)
                    for p_, q_ in want):
                line = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "backbracing"', line)
            out.append(line)
        self.actions = out

    def bg_diag(self, c):
        """bg_diag_cells [(left x, floor y)]: cells whose diagonals are background bracing (a tall device of a later
        module stands in front of them: Vanilla-8's munitions plant, box 170 high, over two storeys)."""
        rows = self.cfg["rows"]
        return any(abs(self.cell_x(c)[0] - x0) < 2 and rows[c[1] + 1] == y0 for x0, y0 in self.cfg.get("bg_diag_cells", []))

    def door_roof_cells(self, key="door_roof_cells"):
        """door_roof_cells [(left x, floor y)]: cells whose roof is a door (an anti-air machine gun fires up through it);
        bg_roof_cells: the same with background bracing."""
        rows = self.cfg["rows"]
        out = set()
        for x0, y0 in self.cfg.get(key, []):
            out |= {c for c in self.all_cells if abs(self.cell_x(c)[0] - x0) < 2 and rows[c[1] + 1] == y0}
        return out

    def build_cell(self, c):
        if c in self.built_cells:
            return True
        # first the cells that hold this one up (require_support); "building" guards against a
        # path to a support that leads back through this cell
        building = self.__dict__.setdefault("building", set())
        if c in building:
            return False
        building.add(c)
        try:
            for d in sorted(getattr(self, "deps", {}).get(c, ()), key=lambda d: -d[1]):
                if d not in self.built_cells and not self.build_cell_path(d):
                    return False
        finally:
            building.discard(c)
        i, j = c
        tl, tr, bl, br = (i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)
        orig = c in self.orig_cells
        for ij in (tl, tr, bl, br):
            if self.nodes[ij][0] not in self.built_nodes and self.ensure_node(ij) is None:
                # build the neighbouring cell first
                return False
        mine_cell = self.devices.get(c) == "mine-platz"
        if not orig and self.is_split(c):
            self.build_split_cell(c)
            self.built_cells.add(c)
            self.build_order.append(c)
            return True
        if not orig:
            if not mine_cell:   # no link on the rock at mine sites (otherwise the mine is blocked)
                self.link(bl, br, "bracing")
            self.link(tl, bl, "backbracing" if self.spans_right((i - 1, j)) or self.in_turbine_row(c) else "bracing")
            if not self.is_split((i + 1, j)):   # the split cell builds that edge in two halves
                self.link(tr, br, self.edge_material(c, "right"))
            self.link(tl, tr, self.edge_material(c, "top"))
            diag = "backbracing" if self.has_device(c) or self.devices.get((i - 1, j)) in LARGE or self.in_turbine_row(c) or self.bg_diag(c) else "bracing"
            if mine_cell:
                diag = "backbracing"
            if (i + j) % 2 == 0:
                self.link(tl, br, diag)
            else:
                self.link(tr, bl, diag)
            # crossbrace the lower layers (|X|) so the fort does not wobble or collapse; with
            # crossbrace_late_y, cells above that height get their second diagonal in a final pass
            # (after all devices), so the weapons are not delayed by a lot of extra wood
            y = self.nodes[tl][1][1]
            if y >= self.cfg.get("crossbrace_y", 1e9) and not mine_cell:
                # the front weapon column (x >= crossbrace_now_x) is crossbraced right away: it is
                # what the enemy shoots at (test match: one 20mm volley cut off the single-braced column)
                if y >= self.cfg.get("crossbrace_late_y", -1e9) or self.cell_x((i, j))[0] >= self.cfg.get("crossbrace_now_x", 1e9):
                    self.crossbrace(c, diag)
                else:
                    self.late_crossbrace.append(c)
        else:
            self.link(bl, br, "bracing")
            if self.is_front(c):
                self.link(tr, br, self.edge_material(c, "right"))
        self.built_cells.add(c)
        self.build_order.append(c)
        self.add_support_struts()
        return True

    def add_support_struts(self):
        """Extra solid struts from the map config, built as soon as both end nodes exist."""
        for pa, pb in self.cfg.get("support_struts", []):
            ia, ib = self.node_at(pa, tol=10), self.node_at(pb, tol=10)
            if ia and ib and self.nodes[ia][0] in self.built_nodes and self.nodes[ib][0] in self.built_nodes:
                self.link(ia, ib, "bracing")

    def single_diagonal(self, c):
        """single_diagonal: cell c keeps one diagonal (two triangles) unless it lies in a crossbrace_keep box
        (x0, x1, y_top, y_floor)."""
        if not self.cfg.get("single_diagonal"):
            return False
        x0, x1 = self.cell_x(c)
        top, floor = self.cfg["rows"][c[1]], self.cfg["rows"][c[1] + 1]
        return not any(x0 >= bx0 - 1 and x1 <= bx1 + 1 and top >= by0 - 1 and floor <= by1 + 1
                       for bx0, bx1, by0, by1 in self.cfg.get("crossbrace_keep", []))

    def crossbrace(self, c, diag=None):
        """Second diagonal of cell c."""
        if self.single_diagonal(c):
            return
        i, j = c
        if diag is None:
            diag = "backbracing" if self.has_device(c) or self.devices.get((i - 1, j)) in LARGE or self.in_turbine_row(c) or self.bg_diag(c) else "bracing"
        if (i + j) % 2 == 0:
            self.link((i + 1, j), (i, j + 1), diag)
        else:
            self.link((i, j), (i + 1, j + 1), diag)

    def large_t(self, c):
        """LinkT of a large weapon in cell c: from large_cells, else near the back post, its body inside the cell."""
        if c in self.large_t_at:
            return self.large_t_at[c]
        narrow = self.cfg.get("large_t_narrow")
        if narrow and self.cell_w(c) < narrow[0]:
            return narrow[1]
        return self.cfg.get("large_t", 0.4)

    def has_device(self, c):
        """A device in cell c that needs background diagonals (not the solid rear half of a large weapon)."""
        d = self.devices.get(c)
        if d is None:
            return False
        return not (self.cfg.get("large_rear_solid") and d.endswith("+") and d[:-1] in LARGE)

    def brace_below(self, c):
        """Crossbrace the cells of a large weapon (its own and the half to the left) and the cells
        below them down to the turbine row: less strain on the links it hangs on (CS_UNSTABLE)."""
        for i in (c[0], c[0] - 1):
            j = c[1]
            while (i, j) in self.built_cells and not self.in_turbine_row((i, j)) and (i, j) not in self.orig_cells:
                self.crossbrace((i, j))
                if (i, j) in self.late_crossbrace:
                    self.late_crossbrace.remove((i, j))
                j += 1

    def cover_tech(self, dev, ia, ib, t):
        """Build every cell the box of tech device dev (on the floor link ia-ib at LinkT t) reaches into before it is
        placed, with background diagonals: the player sees a device that does not stand in front of a closed
        triangle, and from the tech the AI's plan (Michael, 01.11.2026: on Vanilla the upper part of the workshop and
        the upgrade centre stuck out into the open). Returns the cells of the box that could not be built (outside
        the shape: tech_cover closes what the starting fort leaves open there)."""
        a, b = self.nodes[ia][1], self.nodes[ib][1]
        p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        w, top = rules.SIZE[dev][0], rules.BOX_TOP[dev]
        rows, outside = self.cfg["rows"], []
        for j in range(len(rows) - 1):
            if rows[j + 1] <= p[1] - top + 3 or rows[j] >= p[1] - 3:
                continue
            for i in range(len(self.cfg["cols"]) - 1):
                x0, x1 = self.cell_x((i, j))
                if x1 <= p[0] - w + 3 or x0 >= p[0] + w - 3:
                    continue
                c = (i, j)
                self.__dict__.setdefault("tech_box", {})[c] = dev
                if c not in self.all_cells:
                    outside.append(c)
                    continue
                self.devices.setdefault(c, dev + "+")      # background diagonals (the device stands in front)
                # the cell alone, hung on its built neighbours: the cells holding it up (require_support) follow in
                # the plan as before (on Vanilla they put 22 actions in front of the workshop)
                deps = self.__dict__.setdefault("deps", {})
                held = deps.pop(c, None)
                try:
                    ok = c in self.built_cells or self.build_cell(c)
                    if ok and held is not None and not held <= self.built_cells:
                        self.__dict__.setdefault("cover_cells", set()).add(c)
                finally:
                    if held is not None:
                        deps[c] = held
                if not ok and not self.build_cell_path(c):
                    outside.append(c)
        return outside

    def cover_strut(self, pa, pb, mat):
        """tech_cover: one strut closing a triangle over a tech device's box where the grid has no cell (between
        starting-fort nodes, spr_nodes); B is created from A if no node is there yet."""
        keys = []
        for q in (pa, pb):
            k = self.orig_node_at(q) or self.node_at(q, tol=5)
            if k is not None and self.nodes[k][0] not in self.built_nodes and k[0] != "orig":
                self.ensure_node(k, via_material="backbracing")
            keys.append(k)
        ka, kb = keys
        if ka is None or self.nodes[ka][0] not in self.built_nodes:
            self.problems.append("tech cover from (%d,%d): node not built" % tuple(pa))
        elif kb is None:
            self.ws_node(("strut",) + tuple(pb), tuple(pb), ka, mat)
        elif self.nodes[kb][0] not in self.built_nodes:
            self.problems.append("tech cover to (%d,%d): node not built" % tuple(pb))
        else:
            self.link(ka, kb, mat)

    def support_covers(self):
        """The cells holding up the hung tech covers, before the next tech device and at the end of the plan (right
        after the workshop they put 17 actions in front of Vanilla-6's sniper cell; never built early, the starting
        fort's back post 45-48 broke in physics.py under Vanilla-3's munitions plant hung beside the workshop)."""
        for cc in sorted(self.__dict__.get("cover_cells", ()), key=lambda x: -x[1]):
            for d in sorted(self.deps.get(cc, ()), key=lambda d: -d[1]):
                if d not in self.built_cells:
                    self.build_cell_path(d)

    def build_cell_path(self, c):
        """Build a cell; if necessary first the cells on the way from the starting fort."""
        if self.build_cell(c):
            return True
        # breadth-first search from built cells to c
        start = [x for x in self.built_cells]
        prev = {x: None for x in start}
        q = list(start)
        while q:
            x = q.pop(0)
            if x == c:
                break
            for n in ((x[0] + 1, x[1]), (x[0] - 1, x[1]), (x[0], x[1] + 1), (x[0], x[1] - 1)):
                if n in self.all_cells and n not in prev and n not in self.__dict__.get("building", ()):
                    prev[n] = x
                    q.append(n)
        if c not in prev:
            self.problems.append("cell %s not reachable" % (c,))
            return False
        path = []
        x = c
        while x is not None:
            path.append(x)
            x = prev[x]
        for x in reversed(path):
            if not self.build_cell(x):
                self.problems.append("cell %s could not be built" % (x,))
                return False
        return True

    def mortar_slots_cells(self):
        """mortar_slots: [(node A, node B, LinkT)] -> the cell above each slot (its strut lies on the cell's floor;
        on a split edge, a half of it)."""
        out = []
        for pa, pb, t in self.cfg.get("mortar_slots", []):
            # the grid end of the strut (the other end may be the node of a split edge)
            ia = next((k for k in (self.node_at(pa), self.node_at(pb)) if k and k[0] != "split"), None)
            out.append(next((c for c in sorted(self.all_cells) if ia in ((c[0], c[1] + 1), (c[0] + 1, c[1] + 1))
                             and self.cell_x(c)[0] <= min(pa[0], pb[0]) + 1 and self.cell_x(c)[1] >= max(pa[0], pb[0]) - 1), None))
        return out

    def weapon_strut(self, dev):
        """weapon_struts [(node A, node B, LinkT, device)]: a weapon on an explicit strut between two built nodes (grid,
        split-edge or "struts" nodes), e.g. one rising a few degrees from a post to the front post, where it ends at
        the bottom of the weapon's door (Abyss-2, like the player's 20mm and shotgun); taken in order, the upgrade
        goes on the same strut. False if dev has no such strut."""
        used = self.__dict__.setdefault("weapon_struts_used", set())
        for n, (pa, pb, t, d) in enumerate(self.cfg.get("weapon_struts", [])):
            if d != dev or n in used:
                continue
            # a starting-fort node outside the grid too (Stalactites-5: the sniper on the mine pocket's mouth floor)
            built = lambda k: k is not None and self.nodes[k][0] in self.built_nodes
            ka, kb = self.node_at(pa, tol=5), self.node_at(pb, tol=5)
            ka = ka if built(ka) else (self.orig_node_at(pa) or ka)
            kb = kb if built(kb) else (self.orig_node_at(pb) or kb)
            if not ka or not kb or self.nodes[ka][0] not in self.built_nodes or self.nodes[kb][0] not in self.built_nodes:
                self.problems.append("weapon strut %d (%s): nodes not built" % (n, dev))
                return False
            a, b = self.nodes[ka], self.nodes[kb]
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
            self.placed.append((dev, a[1], b[1], t, ("slot", ka, kb)))
            used.add(n)
            return True
        return False

    def weapon_slot(self, dev):
        """weapon_slots [(node A, node B, LinkT, device)]: explicit roof struts for these weapons (also a half of a
        split edge, so two devices share one cell's roof), taken in order. The cell below the strut is built first;
        its upgrade goes on the same strut. False if dev has no free slot."""
        used = self.__dict__.setdefault("weapon_slots_used", set())
        rows = self.cfg["rows"]
        for n, (pa, pb, t, d) in enumerate(self.cfg.get("weapon_slots", [])):
            if d != dev or n in used:
                continue
            x0, x1, y = min(pa[0], pb[0]), max(pa[0], pb[0]), (pa[1] + pb[1]) / 2
            # a strut of the starting fort (both ends its nodes, e.g. Abyss-3's laser on its machine-gun strut, whose
            # cell below is the reactor's), or one outside the grid: it stands already
            on_orig = all(any(math.dist(q, p) <= 5 for q in self.orig.values()) for p in (pa, pb))
            if on_orig or not any(abs(rows[c[1]] - y) < 2 and self.cell_x(c)[0] <= x0 + 1 and self.cell_x(c)[1] >= x1 - 1
                                  for c in self.all_cells):
                ka, kb = self.orig_node_at(pa), self.orig_node_at(pb)
                if ka and kb:
                    # a strut of the starting fort outside the grid (its lower front face): it stands already
                    a, b = self.nodes[ka], self.nodes[kb]
                    self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                        % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
                    self.placed.append((dev, a[1], b[1], t, ("slot", ka, kb)))
                    used.add(n)
                    return True
            x0, x1, y = min(pa[0], pb[0]), max(pa[0], pb[0]), (pa[1] + pb[1]) / 2
            c = next((c for c in sorted(self.all_cells) if abs(rows[c[1]] - y) < 2
                      and self.cell_x(c)[0] <= x0 + 1 and self.cell_x(c)[1] >= x1 - 1), None)
            if c is None or not self.build_cell_path(c):
                self.problems.append("weapon slot %d (%s) not reachable" % (n, dev))
                return False
            i, j = c
            self.link((i, j), (i + 1, j), "bracing")         # the roof (a split edge: both halves and the mid node)
            ka, kb = self.node_at(pa), self.node_at(pb)
            if not ka or not kb or self.nodes[ka][0] not in self.built_nodes or self.nodes[kb][0] not in self.built_nodes:
                self.problems.append("weapon slot %d (%s): strut not built" % (n, dev))
                return False
            a, b = self.nodes[ka], self.nodes[kb]
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
            self.placed.append((dev, a[1], b[1], t, ("slot", ka, kb)))
            self.roof_count[c] = 99            # no turbine beside it on this roof
            self.roof_device[c] = dev
            used.add(n)
            return True
        return False

    def mortar_slot(self, dev):
        """The next free mortar_slots strut: its cell (with its floor, maybe split) is built, then the mortar."""
        n = self.mortar_slots_used = getattr(self, "mortar_slots_used", 0)
        slots = self.cfg.get("mortar_slots", [])
        if n >= len(slots):
            return False
        pa, pb, t = slots[n]
        c = self.mortar_slots_cells()[n]
        if c is None or not self.build_cell_path(c):
            self.problems.append("mortar slot %d not reachable" % n)
            return False
        ka, kb = self.node_at(pa), self.node_at(pb)
        a, b = self.nodes[ka], self.nodes[kb]
        self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                            % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
        self.placed.append((dev, a[1], b[1], t, ("slot", ka, kb)))
        self.mortar_slots_used = n + 1
        return True

    def place_on_floor(self, c, dev, t=0.5):
        i, j = c
        a, b = self.nodes[(i, j + 1)], self.nodes[(i + 1, j + 1)]
        self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                            % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
        self.placed.append((dev, a[1], b[1], t, c))

    def place_on_roof(self, c, dev, t=0.5):
        i, j = c
        a, b = self.nodes[(i, j)], self.nodes[(i + 1, j)]
        self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                            % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
        self.placed.append((dev, a[1], b[1], t, ("roof",) + c))

    def node_at(self, p, tol=30):
        for ij, (nid, q, kind) in self.nodes.items():
            if math.dist(p, q) <= tol:
                return ij
        return None

    def orig_node_at(self, p, tol=5):
        """A node of the starting fort outside the grid (e.g. its lower front face), registered as a built node
        under the key ("orig", id); None if there is none within tol."""
        for nid, q in list(self.orig.items()) + list(self.cfg.get("spr_nodes", {}).items()):
            if math.dist(p, q) <= tol:
                key = ("orig", nid)
                if key not in self.nodes:
                    self.nodes[key] = (nid, q, "orig")
                    self.built_nodes.add(nid)
                return key
        return None

    # --- Choose slots
    def free_cells(self, pred):
        cells = [c for c in sorted(self.all_cells) if c not in self.devices and not self.near_reactor(c)
                 and not self.in_turbine_row(c) and pred(c)]
        return cells

    def explicit_large_cell(self):
        """large_cells: the next free cell of the list [(left x, floor y, LinkT), ...] (or None)."""
        rows = self.cfg["rows"]
        for x0, floor_y, t in self.cfg["large_cells"]:
            for c in sorted(self.cells):
                if abs(self.cell_x(c)[0] - x0) < 2 and rows[c[1] + 1] == floor_y and c not in self.devices:
                    self.large_t_at[c] = t
                    return c
        return None

    def mark_large(self, c, dev):
        """A large weapon in cell c: the half cell behind it is taken ("<dev>+"); with large_cells, the cells
        between it and the front of its storey are its fire lane ("lane": no device, background diagonals,
        door in the front wall), as in weapon_pack's ToGWM2 where the cannons stand behind open cells."""
        self.devices[(c[0] - 1, c[1])] = dev + "+"
        if self.cfg.get("large_cells"):
            i = c[0] + 1
            while (i, c[1]) in self.all_cells and (i, c[1]) not in self.devices:
                self.devices[(i, c[1])] = "lane"
                i += 1

    def choose_weapon_cell(self, dev):
        rows = self.cfg["rows"]
        if dev in LARGE and self.cfg.get("large_cells"):
            return self.explicit_large_cell()
        # weapon_cells: [(left x, floor y, device)], cells given for a weapon (also cells that are not at the front:
        # the weapon fires through the cells ahead of it, whose struts the game recesses when it is placed)
        for wc in self.cfg.get("weapon_cells", []):          # (left x, floor y, device[, LinkT])
            x0, floor_y, d = wc[:3]
            for c in sorted(self.cells):
                # a cell a build step kept for this device (slot_cells), unless its device stands there already
                if d == dev and abs(self.cell_x(c)[0] - x0) < 10 and rows[c[1] + 1] == floor_y and (
                        c not in self.devices or (self.slot_cells.get(c) == d and not any(p[4] == c for p in self.placed))):
                    if len(wc) > 3:
                        self.weapon_t_at[c] = wc[3]
                    return c
        mw = self.cfg.get("weapon_min_w", 0)
        if mw:
            wide = lambda c: self.cell_w(c) >= mw
        else:
            wide = lambda c: True
        avoid_roof = self.cfg.get("mortar_avoid_roof")
        if dev in LOBBED_WEAPONS:
            cands = self.free_cells(lambda c: self.is_top(c) and c in self.cells and wide(c) and not (avoid_roof and self.roof_device.get(c))
                                    and (not self.cfg.get("mortar_open_arc") or self.arc_open(c)))
            cands.sort(key=lambda c: (-c[0], c[1]))     # on top, as far forward as possible
        elif dev in LARGE:
            top = self.cfg.get("large_top_max", 1e9)    # large weapons only in cells whose top is this high or higher
            low = self.cfg.get("large_top_min", -1e9)   # ... and this low or lower (not in the top storey)
            cands = self.free_cells(lambda c: self.is_front(c) and c in self.cells and (c[0] - 1, c[1]) in self.all_cells
                                    and (c[0] - 1, c[1]) not in self.devices and wide(c) and low <= rows[c[1]] <= top)
            cands.sort(key=lambda c: abs(rows[c[1]] - self.cfg.get("large_y", -300)))
        else:
            high = lambda c: dev not in TALL or self.cell_h(c) >= TALL_MIN_H
            # no roof weapon in front of it on its own floor level, now or later (roof_weapons: high roofs ahead
            # stay free for them)
            top = self.variant.get("roof_weapon_max_y", 1e9)
            roofs = [r for r in self.cells if self.is_top(r) and self.cfg["rows"][r[1]] <= top]                 if self.variant.get("roof_weapons") else []
            clear = lambda c: not any(self.roof_in_line(r, c) for r in roofs)
            # weapon_avoid: cells [(left x, floor y, devices)] where these weapons were refused in test matches
            avoid = lambda c: any(abs(self.cell_x(c)[0] - x0) < 2 and rows[c[1] + 1] == fy and dev in devs
                                  for x0, fy, devs in self.cfg.get("weapon_avoid", []))
            cands = self.free_cells(lambda c: self.is_front(c) and c in self.cells and wide(c) and high(c) and clear(c)
                                    and not avoid(c))
            if dev == "machinegun":
                cands.sort(key=lambda c: (abs(rows[c[1]] - self.cfg.get("aa_y", -250)), -c[0]))   # near reactor height: anti-air
            else:
                if self.cfg.get("small_low_first"):
                    cands.sort(key=lambda c: (-rows[c[1]], -c[0]))          # keep the top storeys for large weapons
                else:
                    cands.sort(key=lambda c: (rows[c[1]], -c[0]))           # snipers preferably on top
        if not cands:
            return None
        # some randomness among the best three so that variants differ (weapon_pick_best: always the best one)
        if self.cfg.get("weapon_pick_best"):
            return cands[0]
        return cands[self.rng.randrange(min(2, len(cands)))]

    def place_eco_slot(self, dev):
        """Battery/store on a proven slot of the original plan (node A, node B, LinkT)."""
        for (pa, pb, t) in self.cfg.get("eco_slots", []):
            ia, ib = self.node_at(pa), self.node_at(pb)
            if not ia or not ib:
                continue
            c = (ia[0], ia[1] - 1)
            a, b = self.nodes[ia], self.nodes[ib]
            if c in self.devices or c not in self.all_cells or self.strut_in_body(dev, a[1], b[1], t):
                continue
            if not self.build_cell_path(c):
                continue
            # the node ids exist only once the cell is built (a hanging fort's eco slots are new nodes)
            a, b = self.nodes[ia], self.nodes[ib]
            self.devices[c] = dev
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
            self.placed.append((dev, a[1], b[1], t, c))
            return True
        return False

    def arc_open(self, c, roof=False):
        """No other cell of the fort in the mortar arc of cell c (steeply up and forward); roof: for a mortar
        standing on c's roof instead of its floor."""
        x0, x1 = self.cell_x(c)
        y_floor = self.cfg["rows"][c[1] + (0 if roof else 1)]
        p0 = ((x0 + x1) / 2, y_floor - 20)
        dx, dy = rules.MORTAR_ARC
        for k in range(1, 27):
            q = (p0[0] + dx * k / 26, p0[1] - dy * k / 26)
            for d in self.all_cells:
                if d == c:
                    continue
                dx0, dx1 = self.cell_x(d)
                if dx0 < q[0] < dx1 and self.cfg["rows"][d[1]] < q[1] < self.cfg["rows"][d[1] + 1]:
                    return False
        return True

    def strut_in_body(self, dev, a, b, t):
        """True if dev on the strut a-b (LinkT t) and another device would stand on a strut inside each other's
        body, or ending at a plan-built node just above it: the game turns the wood there into background
        bracing, on which nothing can be placed. Vanilla-3's store on the floor (-3300..-3200, 503) right above the
        upgrade centre at (-3198, 602) was refused with CS_UNSTABLE in both mirrored forts (matches 07./08.11.2026):
        every wood strut at the plan node (-3200, 503), 8 above the box top (91), had turned into background
        bracing (STRESS line), those at (-3300, 503), outside the box's width, had not; the plan nodes sagged 6-10.
        The battery above the workshop (starting fort node 8.6 above its box) stands, so the pad
        (rules.BODY_STRUT_PAD, upwards only) applies to plan-built nodes, which sag, not to the starting fort's."""
        pad = rules.BODY_STRUT_PAD
        new = {tuple(pos) for _nid, pos, kind in self.nodes.values() if kind == "new"}

        def covers(d, q, s0, s1):
            w = rules.SIZE.get(d, (40, 40))[0]
            cx = q[0] + rules.BODY_SHIFT.get(d, 0)
            top = q[1] - rules.BOX_TOP.get(d, 81)
            n = max(2, int(math.dist(s0, s1) / 2))
            for k in range(n + 1):
                x, y = s0[0] + (s1[0] - s0[0]) * k / n, s0[1] + (s1[1] - s0[1]) * k / n
                if abs(x - cx) < w and top < y < q[1] - rules.BODY_MARGIN:
                    return True
            return any(tuple(s) in new and abs(s[0] - cx) < w and top - pad < s[1] < q[1] - rules.BODY_MARGIN
                       for s in (s0, s1))
        p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        later = {d for kind, devs in self.variant.get("plan", []) if kind == "tech" for d in devs} - self.tech_done
        reserved = [(d,) + tuple(self.tech_slots[d][0]) for d in sorted(later) if self.tech_slots.get(d)]
        for d, da, db, dt, *_c in self.placed + reserved + getattr(self, "module_placed", []):
            if d in ("mine", "mine2") or da == db:
                continue
            q = (da[0] + (db[0] - da[0]) * dt, da[1] + (db[1] - da[1]) * dt)
            if covers(d, q, a, b) or covers(dev, p, da, db):
                return True
        return False

    def overlaps_placed(self, dev, p):
        """True if dev at point p would overlap a device already placed beside it at the same height (rules.py:
        half-widths, weapon bodies moved forward; Vanilla-5's upgrade centre beside the factory was refused)."""
        def centre(d, q):
            return q[0] + rules.BODY_SHIFT.get(d, 0)
        w = rules.SIZE.get(dev, (40, 40))[0]
        # tech the plan builds later keeps its first proven slot free (a battery took the spot beside Vanilla-5's
        # upgrade centre before it was built)
        later = {d for kind, devs in self.variant.get("plan", []) if kind == "tech" for d in devs} - self.tech_done
        reserved = [(d,) + tuple(self.tech_slots[d][0]) for d in sorted(later) if self.tech_slots.get(d)]
        for d, a, b, t, *_c in self.placed + reserved + getattr(self, "module_placed", []):
            if d in ("mine", "mine2"):
                continue
            q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            # boxes reach BOX_TOP up from their strut: a tall one (armoury, munitions plant: 170) also covers the row above
            above = lambda dd, y: y - rules.BOX_TOP.get(dd, 81)
            same_band = abs(q[1] - p[1]) < 10 or (above(dev, p[1]) < q[1] - 10 and above(d, q[1]) < p[1] - 10)
            if same_band and abs(centre(d, q) - centre(dev, p)) < w + rules.SIZE.get(d, (40, 40))[0] - 1:
                return True
        return False

    def choose_eco_cell(self, dev=None):
        ground = max(self.cfg["rows"])
        no_ground = self.cfg.get("eco_no_ground")

        def floor_mid(c):
            a, b = self.nodes[(c[0], c[1] + 1)][1], self.nodes[(c[0] + 1, c[1] + 1)][1]
            return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        cands = self.free_cells(lambda c: not self.is_front(c) and (c in self.cells or self.cfg.get("eco_orig", True))
                                and not (no_ground and self.cfg["rows"][c[1] + 1] >= ground)
                                and not (dev and self.overlaps_placed(dev, floor_mid(c)))
                                and not (dev and self.strut_in_body(dev, self.nodes[(c[0], c[1] + 1)][1],
                                                                    self.nodes[(c[0] + 1, c[1] + 1)][1], 0.5)))
        cands.sort(key=lambda c: (-self.cfg["rows"][c[1]], c[0]))
        return cands[0] if cands else None

    def unbuilt_support(self, c, seen=None):
        """Number of unbuilt cells that must be built before c (c included)."""
        seen = set() if seen is None else seen
        if c in self.built_cells or c in seen:
            return 0
        seen.add(c)
        return 1 + sum(self.unbuilt_support(d, seen) for d in getattr(self, "deps", {}).get(c, ()))

    def choose_turbine_floor(self):
        """Free cell of the turbine gallery (floor at turbine_floor_y; a list: the first floor with room), cheapest
        to reach first."""
        min_w = self.cfg.get("turbine_min_w", 0)
        # turbine_floor_x (x0, x1): only cells within these columns (a turbine column at the back)
        fx0, fx1 = self.cfg.get("turbine_floor_x", (-1e9, 1e9))
        # turbine_floor_front: the gallery's front cell may take a turbine too (2v6: a cage on top whose front is open air)
        front_ok = self.cfg.get("turbine_floor_front", False)
        for y in self.turbine_floors():
            cands = [c for c in sorted(self.cells)
                     if self.cfg["rows"][c[1] + 1] == y and (front_ok or not self.is_front(c)) and c not in self.devices
                     and self.cell_x(c)[0] >= fx0 - 1 and self.cell_x(c)[1] <= fx1 + 1
                     and self.cell_w(c) >= min_w
                     # turbine_avoid: (left x, y) where turbines were refused in test matches (the roof = the floor here)
                     and not any(abs(self.cell_x(c)[0] - x0) < 2 and ry == y for x0, ry in self.cfg.get("turbine_avoid", []))]
            cands.sort(key=lambda c: (self.unbuilt_support(c), -c[0]))
            if cands:
                return cands[0]
        return None

    def choose_turbine_roof(self):
        min_w = self.cfg.get("turbine_min_w", 0)
        top = self.cfg.get("turbine_roof_max_y", 1e9)    # only roofs this high or higher (wind)
        cands = [c for c in sorted(self.cells)
                 if self.is_top(c) and (not self.is_front(c) or top < 1e9)
                 and self.cfg["rows"][c[1]] <= top
                 and c not in self.mortar_cells
                 and self.roof_count.get(c, 0) < len(self.cfg.get("roof_turbine_t", [0.5]))
                 and self.devices.get(c) not in LOBBED_WEAPONS
                 and self.cell_w(c) >= min_w
                 # not over a large weapon (the turbine collides with it)
                 and not (min_w and (self.devices.get(c) or "").rstrip("+") in LARGE)
                 # turbine_avoid: roofs [(left x, roof y)] where turbines were refused in test matches
                 and not any(abs(self.cell_x(c)[0] - x0) < 2 and self.cfg["rows"][c[1]] == ry
                             for x0, ry in self.cfg.get("turbine_avoid", []))]
        if self.cfg.get("turbine_cheap_first"):
            # early economy: the roof that needs the fewest unbuilt cells first, then the highest
            cands.sort(key=lambda c: (self.unbuilt_support(c), self.cfg["rows"][c[1]], -c[0]))
        elif self.cfg.get("turbine_narrow_first"):
            cands.sort(key=lambda c: (self.cell_w(c) >= 95, self.cfg["rows"][c[1]], -c[0]))
        else:
            cands.sort(key=lambda c: (self.cfg["rows"][c[1]], c[0]))
        return cands[0] if cands else None

    def roof_in_line(self, r, c):
        """A device on the roof of cell r stands in the line of fire of a weapon in cell c: the roof is c's floor
        level and lies ahead of c (enemy to the right)."""
        return self.cfg["rows"][c[1] + 1] == self.cfg["rows"][r[1]] and self.cell_x(c)[1] <= self.cell_x(r)[0] + 1

    def choose_weapon_roof(self, dev=None):
        """Open roof for a roof weapon (variant roof_weapons: tall devices with nothing above them): a top cell
        without turbine, mortar or other roof device and not in the line of fire of a weapon behind it on the
        same level (mortars: with an open arc, mortar_open_arc); the highest roof first (roof_weapon_low_first:
        the lowest), there as far forward as possible."""
        weapons = [d for d, v in self.devices.items() if v in DIRECT_WEAPONS or v == "reserved"]
        top = self.variant.get("roof_weapon_max_y", 1e9)     # only roofs this high or higher
        taken = {(p[1], p[2]) for p in self.placed}           # struts that already carry a device
        cands = [c for c in sorted(self.cells)
                 if self.is_top(c) and c not in self.mortar_cells and not self.roof_count.get(c)
                 and self.cfg["rows"][c[1]] <= top
                 and (self.nodes[c][1], self.nodes[(c[0] + 1, c[1])][1]) not in taken
                 and self.devices.get(c) not in LOBBED_WEAPONS
                 and (self.devices.get(c) or "").rstrip("+") not in LARGE
                 and not any(self.roof_in_line(c, d) for d in weapons)
                 and not (dev in LOBBED_WEAPONS and self.cfg.get("mortar_open_arc") and not self.arc_open(c, roof=True))
                 # roof_weapon_cells: [(left x, roof y)], the only roofs for roof weapons (e.g. out of mortar arcs)
                 and (not self.cfg.get("roof_weapon_cells") or any(
                     abs(self.cell_x(c)[0] - x0) < 2 and self.cfg["rows"][c[1]] == ry for x0, ry in self.cfg["roof_weapon_cells"]))]
        low = -1 if self.variant.get("roof_weapon_low_first") else 1
        cands.sort(key=lambda c: (low * self.cfg["rows"][c[1]], -c[0]))
        return cands[0] if cands else None

    # --- Main flow
    def generate(self, variant):
        self.variant = variant
        self.cfg = dict(self.cfg, **variant.get("cfg", {}))     # per-variant overrides of the map config
        self.tech_slots = dict(self.cfg["tech_slots"])
        self.tech_slots.update(variant.get("tech_slots", {}))
        self.build_lattice()
        self.select_cells(variant["shape"])
        self.connect_tower()
        self.built_cells = set()
        self.build_order = []
        self.late_crossbrace = []
        self.roof_device = {}
        self.roof_count = {}           # turbines per roof cell (roof_turbine_t: their LinkT positions)
        self.split_slots = {}          # split cell -> its sandbag struts ("floor", "mid")
        self.weapon_t_at = {}          # cell -> LinkT of its weapon (weapon_cells)
        self.mines_done = 0
        self.mortar_cells = set()      # top cells reserved for mortars (no turbine on their door roof)
        # the starting fort counts as built
        for c in self.orig_cells:
            self.built_cells.add(c)
        # cells whose floor lies on a mine site stay free (the mine sits on the rock below)
        for m in self.cfg["mines"]:
            gx, gy = m["ground"]
            for c in self.all_cells:
                a, b = self.nodes[(c[0], c[1] + 1)][1], self.nodes[(c[0] + 1, c[1] + 1)][1]
                if min(a[0], b[0]) - 40 <= gx <= max(a[0], b[0]) + 40 and abs((a[1] + b[1]) / 2 - gy) < 20:
                    self.devices[c] = "mine-platz"
        # cells whose floor strut already carries a device of the starting fort stay free (orig_devices); the cell
        # counts as holding that device, so a weapon there gets its door and clear diagonals like a planned one
        for x0, floor_y in self.cfg.get("lane_cells", []):
            # lane_cells: [(left x, floor y)], cells a weapon behind fires through (door in front, background
            # diagonals, no device)
            for c in self.all_cells:
                if abs(self.cell_x(c)[0] - x0) < 2 and self.cfg["rows"][c[1] + 1] == floor_y:
                    self.devices[c] = "lane"
        for pa, pb, dev, *_ in self.cfg.get("orig_devices", []):
            ia, ib = self.node_at(pa), self.node_at(pb)
            if ia and ib:
                c = (min(ia[0], ib[0]), ia[1] - 1)
                if c in self.all_cells:
                    self.devices[c] = dev
        # mortar_slots and the split sandbag cell are taken before any cell is reserved
        for c in self.mortar_slots_cells():
            if c is not None:
                self.devices[c] = "mortar"
                self.mortar_cells.add(c)
        for c in self.all_cells:
            if self.is_split(c) and self.cfg.get("sandbag_slots"):
                self.devices[c] = "sandbags"
        # reserve the cells of large weapons first, so early small weapons do not take them
        self.reserved = {}
        self.large_t_at = {}           # cell -> LinkT of its large weapon (large_cells)
        if self.cfg.get("reserve_mortar"):
            skip = len(self.cfg.get("mortar_slots", []))     # the first mortars take their slots
            for step, items in variant["plan"]:
                for dev in items:
                    if dev in LOBBED_WEAPONS and step == "weapons" and skip:
                        skip -= 1
                        continue
                    if dev in LOBBED_WEAPONS and step == "weapons":
                        c = self.choose_weapon_cell(dev)
                        if c is not None:
                            self.reserved.setdefault(dev, []).append(c)
                            self.devices[c] = "reserved"
                            self.mortar_cells.add(c)
        if self.cfg.get("reserve_large"):
            for step, items in variant["plan"]:
                for dev in items:
                    if dev in LARGE and step == "weapons":
                        c = self.choose_weapon_cell(dev)
                        if c is not None:
                            self.reserved.setdefault(dev, []).append(c)
                            self.devices[c] = "reserved"
                            self.mark_large(c, dev)
        if variant.get("reserve_tall"):
            # tall front weapons (rockets) take the few storeys that are high enough before anything else, the
            # lowest first, so the high roofs stay out of their lines of fire (roof weapons)
            roof = variant.get("roof_weapons", ())
            low_first = self.cfg.get("small_low_first")
            self.cfg["small_low_first"] = True
            for step, items in variant["plan"]:
                for dev in items:
                    if dev in TALL and dev not in roof and step == "weapons":
                        c = self.choose_weapon_cell(dev)
                        if c is not None:
                            self.reserved.setdefault(dev, []).append(c)
                            self.devices[c] = "reserved"
            self.cfg["small_low_first"] = low_first
            # build their structure right away: on Abyss the lowest one (y -250..-95 above the reactor) is the way
            # up to the top of the starting fort; left for later, the turbines and mines were not reachable
            for c in sorted(c for cs in self.reserved.values() for c in cs):
                self.build_cell_path(c)
        # footing: struts ("struts" step format) built before the first plan step, e.g. a foundation in front of the
        # starting fort's front posts that carries their load past the front ground post (Vanilla)
        for s in self.cfg.get("footing", []):
            self.add("struts", s)
        self.modules = []
        self.module_placed = []        # devices of the modules (kept clear by the plan's eco devices)
        for si, (step, items) in enumerate(variant["plan"]):
            for dev in items:
                self.add(step, dev)
            for m in variant.get("modules", []):
                if m["after"] == si + 1:
                    self.gen_module(m)
        # finish building the remaining cells of the shape (structure + armour);
        # bottom_up: lower layers first, so the fort does not grow top-heavy
        sign = -1 if self.cfg.get("bottom_up") else 1
        for c in sorted(self.cells, key=lambda c: (sign * self.cfg["rows"][c[1]], c[0])):
            self.build_cell_path(c)
        # deferred crossbracing, bottom up
        for c in sorted(self.late_crossbrace, key=lambda c: (-self.cfg["rows"][c[1]], c[0])):
            self.crossbrace(c)
        # modules with "after": "end": on the whole plan, its remaining cells included (Stalactites-5: a module
        # generated after the last step built the cells the plan builds later itself)
        for m in variant.get("modules", []):
            if m["after"] == "end":
                self.gen_module(m)
        self.finalise_woodspam()
        self.hide_box()
        self.clear_boxes()
        self.bg_struts()
        if self.cfg.get("clear_fire_lines"):
            self.clear_fire_lines()
        if self.cfg.get("split_doors"):
            self.split_doors()
        self.module_swaps(variant)
        self.snapshot_at, n = {}, 0
        for l in self.actions:
            if l.startswith("-- MARK snapshot:"):
                self.snapshot_at[l[len("-- MARK snapshot:"):]] = n
            elif not l.startswith("-- MARK "):
                n += 1
        self.actions = [l for l in self.actions if not l.startswith("-- MARK ")]
        # in the variant's order: the order the AI goes by when several modules fire at once
        names = [m["name"] for m in variant.get("modules", [])]
        self.modules.sort(key=lambda m: names.index(m["name"]))
        self.module_requires()
        self.tag_sockets()
        return self

    def module_swaps(self, variant):
        """A module's "swaps" [(point A, point B, material)]: a plan strut between the nodes at A and B gets another
        material when the module goes in (a CREATE_LINK on a finished strut swaps it, .dev/docs/building-rules.md). Resolved
        here, after the final passes, so the strut may be one they built (Vanilla-8's door layers, split_doors); the
        CREATE_LINK goes first in the module's lines, and module_requires waits for the plan action that builds the strut."""
        specs = {m["name"]: m["swaps"] for m in variant.get("modules", []) if m.get("swaps")}
        if not specs:
            return
        acts = parse_lines([l for l in self.actions if not l.startswith("-- MARK ")])
        pos = dict(self.orig)
        pos.update(node_positions(acts))
        built = {}
        for k, a in enumerate(acts, 1):
            if a["Type"] in ("CREATE_NODE", "CREATE_LINK"):
                built[frozenset((a["OriginalNodeAId"], a["OriginalNodeBId"]))] = k

        def node(p):
            near = [(math.dist(q, p), n) for n, q in pos.items() if math.dist(q, p) < 1.5]
            return min(near)[1] if near else None
        for m in self.modules:
            for pa, pb, mat in specs.get(m["name"], ()):
                ia, ib = node(pa), node(pb)
                pair = frozenset((ia, ib))
                if ia is None or ib is None or pair not in built:
                    self.problems.append("module %s: no plan strut %s-%s to swap" % (m["name"], pa, pb))
                    continue
                line = ('{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "%s" },'
                        % (ia, self._fmt(pos[ia]), ib, self._fmt(pos[ib]), mat))
                m["lines"] = [line] + m["lines"]
                m["swap_after"] = max(m.get("swap_after", 0), built[pair])
                m["swaps_n"] = m.get("swaps_n", 0) + 1

    def socket_of(self, line):
        """The socket (variant "sockets") a CREATE_DEVICE line stands in: its strut point inside the socket's cell, on
        the cell's floor. None for any other line."""
        import re
        if "CREATE_DEVICE" not in line or "GroundPosition" in line:
            return None
        pts = [(float(a), float(b)) for a, b in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
        t = float(re.search(r"LinkT = (-?[\d.]+)", line).group(1))
        if len(pts) < 2:
            return None
        (ax, ay), (bx, by) = pts[:2]
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        rows = self.cfg["rows"]
        for sk in self.variant.get("sockets", []):
            x0, y0 = sk["cell"]
            c = next((c for c in self.all_cells if abs(self.cell_x(c)[0] - x0) < 2 and rows[c[1] + 1] == y0), None)
            if c is None and "x1" not in sk:
                continue
            # x1: a socket outside the fort's shape, on a storey only its module builds (Vanilla-8's D1)
            x1 = sk.get("x1") or self.cell_x(c)[1]
            if x0 - 1 <= px <= x1 + 1 and abs(py - y0) < 8:
                return sk["name"]
        return None

    def tag_sockets(self):
        """Bastion: every device line in a socket gets Socket = "<name>" (plan and modules; the AI keeps its socket
        state by it), and each socket's alternative loadouts (variant "loadouts" {kind: [devices]}) are checked with
        rules.py in its place: the socket's first device line swapped for the candidate, its later devices (upgrades)
        left out; a candidate that adds rule errors is dropped (self.socket_loadouts)."""
        sockets = self.variant.get("sockets")
        if not sockets:
            return
        def tag(lines):
            out = []
            for line in lines:
                sk = self.socket_of(line)
                out.append(line[:-len(" },")] + ', Socket = "%s" },' % sk if sk and line.endswith(" },") else line)
            return out
        self.actions = tag(self.actions)
        for m in self.modules:
            m["lines"] = tag(m["lines"])
        self.socket_loadouts = {}
        for sk in sockets:
            name, cands = sk["name"], self.variant.get("loadouts", {}).get(sk["kind"], [])
            # the socket's first device: in the plan, or in the first module that fills it (with that module inserted)
            acts = None
            for lines in [self.actions] + [self.with_module(m) for m in self.modules if m.get("loadout") not in SINGLE_USE]:
                if any('Socket = "%s"' % name in l for l in lines):
                    acts = lines
                    break
            if acts is None or not cands:
                self.socket_loadouts[name] = [sk.get("default")] if sk.get("default") else []
                continue
            idx = [k for k, l in enumerate(acts) if 'Socket = "%s"' % name in l]
            base_errors = len(rules.check_plan(parse_lines([l for k, l in enumerate(acts) if k not in idx[1:]]))[0])
            ok, why = [], []
            for cand in cands:
                test = [re.sub(r'DeviceSaveName = "\w+"', 'DeviceSaveName = "%s"' % cand, l) if k == idx[0] else l
                        for k, l in enumerate(acts) if k not in idx[1:]]
                errs = rules.check_plan(parse_lines(test))[0]
                if len(errs) <= base_errors:
                    ok.append(cand)
                else:
                    why.append("%s (%s)" % (cand, errs[-1]))
            self.socket_loadouts[name] = ok
            self.problems.append("socket %s loadouts: %s%s" % (name, ", ".join(ok) or "-",
                                 "; dropped " + "; ".join(why) if why else ""))

    def gen_module(self, m):
        """A reactive build module (.dev/docs/ai.md): its steps are generated on the plan as it stands after m["after"]
        steps, then the plan state is restored and the plan goes on as if the module did not exist. Its devices'
        cells stay reserved, so the plan puts nothing there. Its new nodes get ids of their own (20000 + 1000 per
        module): module and plan never share an id, and the plan stays the same with or without modules (the AI may
        build the module before or after any later part of the plan; nodes at one place are snapped together by the
        game's AI). m["cfg"] / m["variant"]: overrides while the module is generated (e.g. weapon_cells, roof_weapons)."""
        keep = ("t", "cfg", "variant", "rng")
        saved = copy.deepcopy({k: v for k, v in self.__dict__.items() if k not in keep})
        saved_cfg, saved_variant = self.cfg, self.variant
        self.cfg = dict(self.cfg, **m.get("cfg", {}))
        self.variant = dict(self.variant, **m.get("variant", {}))
        self.next_id = 20000 + 1000 * len(self.modules)
        rng_state = self.rng.getstate()
        n0, p0 = len(self.actions), len(self.problems)
        self.action_floor = n0
        # the devices of earlier modules count as placed (a later module may upgrade them, trigger "after")
        self.placed = self.placed + self.module_placed
        for step, items in m["plan"]:
            for dev in items:
                self.add(step, dev)
        lines = self.actions[n0:]
        problems = ["module %s: %s" % (m["name"], pr) for pr in self.problems[p0:]]
        cells = [c for c, d in self.devices.items() if saved["devices"].get(c) != d]
        mortar_cells = self.mortar_cells - saved["mortar_cells"]
        placed = [p for p in self.placed if p not in saved["placed"] and p not in saved["module_placed"]]
        for k in [k for k in self.__dict__ if k not in keep and k not in saved]:
            delattr(self, k)
        self.__dict__.update(saved)
        self.cfg, self.variant = saved_cfg, saved_variant
        self.rng.setstate(rng_state)
        # where the snapshot ended in the plan (snapshot_at, counted after the final passes)
        self.actions.append("-- MARK snapshot:%s" % m["name"])
        for c in cells:
            self.devices[c] = "module"
        self.mortar_cells |= mortar_cells
        self.module_placed += placed
        self.problems += problems
        tr = m["trigger"]
        self.modules.append({"name": m["name"], "types": list(tr.get("types", ())), "count": tr.get("count", 1),
                             "time": tr.get("time"), "after": tr.get("after"), "surplus": tr.get("surplus"),
                             "zone": tr.get("zone"), "damage": tr.get("damage"), "postures": tr.get("postures"),
                             "storage": tr.get("storage"), "afford": tr.get("afford"), "built": tr.get("built"), "energy_above": tr.get("energy_above"), "tech": tr.get("tech"), "no_tech": tr.get("no_tech"), "drawn": tr.get("drawn"), "heavy_done": tr.get("heavy_done"), "heavy_built": tr.get("heavy_built"), "reserve": tr.get("reserve"), "heavy": tr.get("heavy"), "branch": tr.get("branch"),
                             "replace": m.get("replace"), "retire": m.get("retire"),
                             "socket": m.get("socket"), "loadout": m.get("loadout"), "repeat": m.get("repeat"),
                             "cooldown": m.get("cooldown"), "lines": lines})

    def module_requires(self):
        """Requires of each module: the last plan action it builds on (nodes, struts), and its devices' tech (a
        mortar only after the plan's workshop)."""
        plan = parse_lines(self.actions)
        for m in self.modules:
            mod = parse_lines(m["lines"])
            req = module_requires(plan, mod)
            for a in mod:
                need = self.prereq(a.get("DeviceSaveName", ""))
                if need:
                    k = next((k for k, b in enumerate(plan, 1) if b.get("DeviceSaveName") == need), None)
                    if k is None:
                        self.problems.append("module %s: %s needs %s, which the plan does not build" % (m["name"], a["DeviceSaveName"], need))
                    else:
                        req = max(req, k)
                # an upgrade waits for its base device in the plan (Vanilla-8's late upgrades: the plant no longer holds them back)
                base = UPGRADE_OF.get(a.get("DeviceSaveName", ""))
                if base:
                    same = lambda b: all(b.get(key) == a.get(key) for key in ("PosA", "PosB", "GroundPosition"))
                    req = max([req] + [k for k, b in enumerate(plan, 1) if b.get("DeviceSaveName") == base and same(b)])
            # a plan strut in a module weapon's line of fire, built after the module, is not recessed by the game:
            # the module waits until it stands
            for _ in range(20):
                acts = plan[:req] + mod + plan[req:]
                pos, links, devices, _g = rules.build_state(acts)
                later = req
                for name, ia, ib, t, pair, kd in devices:
                    if req <= kd < req + len(mod) and ia in pos and ib in pos:
                        for b in rules.fire_blockers(links, pos, name, rules._point(pos, ia, ib, t), kd):
                            if b[3] >= req + len(mod):
                                later = max(later, b[3] - len(mod) + 1)
                if later == req:
                    break
                req = later
            # a tech device (cover_tech) is hidden by the cells built up to the module's snapshot: not before them
            # (Vanilla-8's factory module, placed right after its strut, stood 42 of 54 box points in the open)
            if any(a.get("DeviceSaveName", "") in TECH for a in mod):
                req = max(req, self.snapshot_index(m))
            # a swapped plan strut (module_swaps) must be finished first, or the swap has no effect
            req = max(req, m.get("swap_after", 0))
            m["requires"] = req
            # struts the plan builds too (only after the module's snapshot): the module then builds them without the
            # plan's later changes (hidden cage, woodspam, cleared fire lines); move its "after" past them
            plan_struts = {frozenset((tuple(a.get("PosA") or ()), tuple(a.get("NewNodePos") or a.get("PosB") or ())))
                           for a in plan if a["Type"] in ("CREATE_NODE", "CREATE_LINK")}
            dup = sum(1 for a in mod if a["Type"] in ("CREATE_NODE", "CREATE_LINK") and frozenset(
                (tuple(a.get("PosA") or ()), tuple(a.get("NewNodePos") or a.get("PosB") or ()))) in plan_struts)
            dup -= m.get("swaps_n", 0)          # module_swaps: rebuilding a plan strut in another material is the point
            if dup:
                self.problems.append("module %s builds %d struts the plan also builds later" % (m["name"], dup))

    def snapshot_index(self, m):
        """The number of plan actions before the module's snapshot point (gen_module, after its "after" steps), in the
        final plan (a marker line kept through the final passes)."""
        return getattr(self, "snapshot_at", {}).get(m["name"], 0)

    def with_module(self, m):
        """The plan's actions with the module inserted right after its Requires (the earliest the AI may build it)."""
        k = m["requires"]
        return self.actions[:k] + m["lines"] + self.actions[k:]

    def hide_box(self):
        """hidden_box (x0, x1, y_top, y_floor): every strut of these cells except their floor and struts carrying a
        device becomes background
        bracing, built only once. The enemy cannot see through it, and mortar shells pass through it (the built-in
        AI checks only the terrain for lobbed weapons, TargetObstructed), so mortars on the floor stay hidden."""
        boxes = self.cfg.get("hidden_box")
        if not boxes:
            return
        import re
        if not isinstance(boxes[0], (list, tuple)):
            boxes = [boxes]                # one box or a list of them
        y_floor_of = lambda a, b: next(bx[3] for bx in boxes if all(
            bx[0] - 1 <= p[0] <= bx[1] + 1 and bx[2] - 1 <= p[1] <= bx[3] + 3 for p in (a, b)))
        def inside2(a, b):
            return any(all(bx[0] - 1 <= p[0] <= bx[1] + 1 and bx[2] - 1 <= p[1] <= bx[3] + 3 for p in (a, b))
                       for bx in boxes)
        # struts that carry a device stay solid (background bracing cannot carry devices)
        # (also the platforms of the modules' devices: the plan builds them, the module only adds the device)
        carry = {frozenset((tuple(a), tuple(b))) for d, a, b, t, c in self.placed + self.module_placed if c is not None}
        seen, out = set(), []
        for line in self.actions:
            pts = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
            ids = re.findall(r"OriginalNode[AB]Id = (\d+)", line)
            if ("CREATE_LINK" in line or "CREATE_NODE" in line) and len(pts) >= 2:
                a, b = pts[-2], pts[-1]
                if inside2(a, b) and min(a[1], b[1]) < y_floor_of(a, b) - 3 and frozenset((a, b)) not in carry:
                    pair = frozenset(ids)
                    if pair in seen:
                        continue
                    seen.add(pair)
                    line = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "backbracing"', line)
            out.append(line)
        self.actions = out

    def clear_boxes(self):
        """clear_boxes [device, ...]: every foreground strut crossing the box of such a device (its half-width
        SIZE[0] to both sides of its strut point, BOX_TOP above it; the posts at its own strut's ends excluded) becomes
        background bracing, so a device can stand inside a block of storeys (Abyss-2's munitions plant, box 170 high,
        under the starting fort): devices stand in front of background bracing. clear_boxes_tilted: the box square to
        the device's strut and shifted by its BODY_SHIFT, as it stands on a sloping strut (Abyss-2's weapons)."""
        names = set(self.cfg.get("clear_boxes", ()))
        if not names:
            return
        import re
        pos, links, devices, _ = rules.build_state(parse_lines(self.actions))
        hit = set()
        for name, ia, ib, t, pair, kd in devices:
            if name not in names or ia not in pos or ib not in pos:
                continue
            p = rules._point(pos, ia, ib, t)
            w, top = rules.SIZE[name][0], rules.BOX_TOP[name]
            L = math.dist(pos[ia], pos[ib])
            u = ((pos[ib][0] - pos[ia][0]) / L, (pos[ib][1] - pos[ia][1]) / L)
            nrm = (u[1], -u[0])                              # square to the strut, upward (y grows downward)
            if not self.cfg.get("clear_boxes_tilted"):
                u, nrm = (1.0, 0.0), (0.0, -1.0)
            for k in range(-4, 5):
                s_ = (rules.BODY_SHIFT.get(name, 0) if self.cfg.get("clear_boxes_tilted") else 0) + (w - 2) * k / 4
                q = (p[0] + u[0] * s_, p[1] + u[1] * s_)
                rays = [((q[0] + nrm[0] * 3, q[1] + nrm[1] * 3), (q[0] + nrm[0] * top, q[1] + nrm[1] * top))]
                if self.cfg.get("clear_boxes_tilted") and k in (-4, 4):
                    # the box's top and bottom edges too: a strut clipping a corner of the tilted box crosses no ray
                    c0 = rules.BODY_SHIFT.get(name, 0) - (w - 2)
                    c1 = rules.BODY_SHIFT.get(name, 0) + (w - 2)
                    rays += [((p[0] + u[0] * c0 + nrm[0] * hh, p[1] + u[1] * c0 + nrm[1] * hh),
                              (p[0] + u[0] * c1 + nrm[0] * hh, p[1] + u[1] * c1 + nrm[1] * hh)) for hh in (3, top)]
                for m, a, b, kk, pr in [hit for r0, r1 in rays for hit in rules._blocking(links, pos, r0, r1, skip={pair})]:
                    if ia not in pr and ib not in pr:
                        hit.add(pr)
        node_re = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
        out = []
        for line in self.actions:
            m = node_re.search(line)
            if m and ("CREATE_LINK" in line or "CREATE_NODE" in line) and \
                    frozenset((int(m.group(1)), int(m.group(2)))) in hit:
                line = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "backbracing"', line)
            out.append(line)
        self.actions = out

    def door_span(self, y_top, y_floor, y_hi, y_lo):
        """The shortest door on a front post from y_top down to y_floor that covers y_hi..y_lo (the shot): (door top,
        door bottom), at least DOOR_MIN long; the armour left above or below it is either none or at least
        MIN_STRUT. None if no split is shorter than the whole post."""
        best = None
        tops = [y_top] + [y_top + MIN_STRUT + 0.5 * k for k in range(int((y_hi - y_top - MIN_STRUT) / 0.5) + 1)]
        bots = [y_floor] + [y_floor - MIN_STRUT - 0.5 * k for k in range(int((y_floor - MIN_STRUT - y_lo) / 0.5) + 1)]
        for dt in tops:
            for db in bots:
                if dt <= y_hi and db >= y_lo and db - dt >= DOOR_MIN:
                    if best is None or db - dt < best[1] - best[0]:
                        best = (dt, db)
        if best is None or best == (y_top, y_floor):
            return None
        return best

    def split_doors(self):
        """split_doors: the door of a front post in front of a direct-fire weapon (DOOR_WEAPONS) is only as long
        as the shot needs: a door opens and closes at DoorSpeed 50 per second, and the player snipes into it
        while it is open. The post is rebuilt in up to three pieces (armour, door, armour) through new nodes, each
        braced with background bracing to the cell's back corners. Where the barrel is, is not certain: the
        door covers both estimates, the weapon file's RecessionBox height (BARREL_H) and rules.py's muzzle (0.6 of
        the device's height), +- 12.5 (the margin of the Vanilla-2 sniper door, its muzzle 44 behind it, which
        fired in a test match), plus ~5 degrees of aim per unit of distance beyond that. Machine guns keep their
        full doors: in this mod they only fire anti-air, at steep angles."""
        import re
        node_re = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
        pts_re = re.compile(r"x = (-?[\d.]+), y = (-?[\d.]+)")
        pos, made = {}, {}                       # node id -> position, -> index of the action creating it
        for k, line in enumerate(self.actions):
            m = node_re.search(line)
            pts = [(float(a), float(b)) for a, b in pts_re.findall(line)]
            if not m or len(pts) < 2:
                continue
            a, b = int(m.group(1)), int(m.group(2))
            pos.setdefault(a, pts[0])
            if "CREATE_NODE" in line:
                pos[b] = pts[1]
                made.setdefault(b, k)
            elif "CREATE_LINK" in line:
                pos.setdefault(b, pts[1])
        # final material of every strut, and where it is first built
        first, final = {}, {}
        for k, line in enumerate(self.actions):
            m = node_re.search(line)
            if m and ("CREATE_NODE" in line or "CREATE_LINK" in line):
                pair = frozenset((int(m.group(1)), int(m.group(2))))
                first.setdefault(pair, k)
                final[pair] = re.search(r'MaterialSaveName = "(\w+)"', line).group(1)
        # the modules' weapons too (Vanilla-6's sniper: its door is in the core plan)
        # door_split_skip [floor y]: a module's weapon on that floor leaves the plan's door alone (Vanilla-8's heavy4 in the
        # mortar nest, which brings its own second door: the mortars keep their whole door until then)
        skip_floors = self.cfg.get("door_split_skip", ())
        weapons = [(d, a, b, t) for d, a, b, t, c in self.placed + getattr(self, "module_placed", []) if d in DOOR_WEAPONS
                   and not any(abs((a[1] + b[1]) / 2 - y) < 8 for y in skip_floors)]
        # door_posts [(x, y_top, y_floor)]: front posts split like doors although they are not doors (e.g. background
        # bracing in a hidden storey); door_rest [((x, y_top, y_floor), material)]: the material of a split post's
        # pieces above and below its door (default armour; background bracing where turbines need the wind)
        def listed(p, q, entries):
            for x0, yt, yf in entries:
                if abs(p[0] - x0) < 3 and abs(q[0] - x0) < 3 and {round(p[1]), round(q[1])} == {round(yt), round(yf)}:
                    return True
            return False
        edits = {}                                   # action index -> replacement lines; None drops it
        appended = []                                # (insert after index, line)
        outer = []                                   # door_layers: (top node, bottom node, action) of each outermost door
        for pair, mat in final.items():
            ia, ib = tuple(pair)
            pa, pb = pos[ia], pos[ib]
            if mat != "door" and not listed(pa, pb, self.cfg.get("door_posts", [])):
                continue
            if abs(pa[0] - pb[0]) > 8:
                continue                             # only (nearly) vertical front posts
            top_id, bot_id = (ia, ib) if pa[1] < pb[1] else (ib, ia)
            y_top, y_floor, x = pos[top_id][1], pos[bot_id][1], (pa[0] + pb[0]) / 2
            behind = [(d, a, b, t) for d, a, b, t in weapons if abs((a[1] + b[1]) / 2 - y_floor) < 8
                      and x - 320 < a[0] + (b[0] - a[0]) * t < x]
            if not behind:
                continue
            d, a, b, t = max(behind, key=lambda w: w[1][0] + (w[2][0] - w[1][0]) * w[3])
            muzzle = a[0] + (b[0] - a[0]) * t + BARREL_LEN[d]
            margin = 12.5 + 0.09 * max(0.0, x - muzzle - 44)
            y_strut = (a[1] + b[1]) / 2
            # door_loadouts: the door covers the barrels of every direct weapon the socket may get later (Bastion's
            # B sockets: sniper, 20mm, laser, firebeam), not only of the one it is built for
            x_dev = a[0] + (b[0] - a[0]) * t
            spanw = [d] + ([w for w in self.variant.get("loadouts", {}).get("direct", []) if w in DOOR_WEAPONS and w != d]
                           if self.cfg.get("door_loadouts") else [])
            y_hi, y_lo, h_top = [], [], 0.0
            for w in spanw:
                mg = 12.5 + 0.09 * max(0.0, x - (x_dev + BARREL_LEN[w]) - 44)
                lo, hi = sorted((BARREL_H[w], 0.6 * rules.SIZE.get(w, (40, 40))[1]))
                y_hi.append(y_strut - hi - mg)
                y_lo.append(y_strut - lo + mg)
                h_top = max(h_top, hi)
            # door_aim_up (degrees): the door's top on the line rising at that angle from the weapon (+12.5); the
            # sniper's shell falls ~177 over the 6000 to the enemy fort, its top storeys need ~8-10 degrees (Vanilla-8
            # test 3, 03.11.2026: doors cut to the barrel +- 12.5 let the snipers hit only the lower storeys). The
            # door layers in front follow the same line (self._aim_top)
            # A dict gives each weapon its own angle. door_aim_whole: a shell that drops needs the angle more than a short
            # door, so where less than MIN_STRUT of armour would stay above the line the door takes the whole post top
            # (Vanilla-3, 2v2 of 07.11.2026: armour 18 above the barrel, ~3.4 degrees up, the 20mm never reached the upper fort)
            aim = self.cfg.get("door_aim_up")
            if isinstance(aim, dict):
                aim = aim.get(d, aim.get("default"))
            self._aim_top = (lambda xx, ys=y_strut, h=h_top, x0=x_dev, ta=math.tan(math.radians(aim)):
                             ys - h - 12.5 - ta * (xx - x0)) if aim else None
            if self._aim_top:
                # a little less aim rather than a whole-post door (the armour above at least MIN_STRUT)
                # (not where the post's rest is background bracing: shots pass that, the door can stay short)
                bg_rest = any(listed(pa, pb, [post]) and m_ == "backbracing" for post, m_ in self.cfg.get("door_rest", []))
                whole = d in self.cfg.get("door_aim_whole", ()) and not bg_rest and self._aim_top(x) < y_top + MIN_STRUT
                y_hi.append(y_top if whole else max(self._aim_top(x), y_top + MIN_STRUT))
            span = self.door_span(y_top, y_floor, min(y_hi), max(y_lo))
            boxes = []
            for dv, da, db_, dtt, dc in self.placed:
                y0 = (da[1] + db_[1]) / 2
                dx = da[0] + (db_[0] - da[0]) * dtt
                if dv in rules.BOX_TOP and (abs(y0 - y_floor) < 8 or abs(y0 - y_top) < 8) and x - 220 < dx < x:
                    half = rules.SIZE.get(dv, (40, 40))[0] / 2
                    boxes.append((dx - half, dx + half, y0 - rules.BOX_TOP[dv], y0))
            # door_layer_skip [(x, y_floor)]: door posts that keep a single door (a layer hanging there overloads the fort)
            layers = not any(abs(x - sx) < 3 and abs(y_floor - sy) < 3 for sx, sy in self.cfg.get("door_layer_skip", []))
            if span is None:
                # a door already as short as the shot needs (e.g. Vanilla-2's sniper door, cut by split_edges) still
                # gets its layers
                if mat == "door" and layers:
                    outer.append(self.door_layers(d, x, top_id, bot_id, pos, first[pair], made, first, final, edits, appended))
                continue
            dt, db = span
            # the pieces from the top down, with their materials
            ys = [y_top] + ([dt] if dt > y_top else []) + ([db] if db < y_floor else []) + [y_floor]
            rest = next((m_ for post, m_ in self.cfg.get("door_rest", []) if listed(pa, pb, [post])), "armour")
            mats = []
            for y0, y1 in zip(ys, ys[1:]):
                mats.append("door" if y0 >= dt - 0.01 and y1 <= db + 0.01 else rest)
            ids = [top_id]
            for y in ys[1:-1]:
                ids.append(self.next_id)
                pos[self.next_id] = (x, y)
                self.next_id += 1
            ids.append(bot_id)
            k0 = first[pair]
            # build from the end that exists first: the source of a CREATE_NODE, or either end of a CREATE_LINK
            created = "CREATE_NODE" in self.actions[k0]
            src = int(node_re.search(self.actions[k0]).group(1)) if created else bot_id
            chain = list(zip(ids, ids[1:], mats))
            if src == bot_id:
                chain = [(q, p_, m_) for p_, q, m_ in reversed(chain)]
            lines = []
            for n, (p_, q, m_) in enumerate(chain):
                last = n == len(chain) - 1
                if last and not created:
                    lines.append('{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "%s" },'
                                 % (p_, self._fmt(pos[p_]), q, self._fmt(pos[q]), m_))
                else:
                    lines.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                                 % (p_, self._fmt(pos[p_]), q, self._fmt(pos[q]), m_))
            # braces from each new node to the cell's back corners (the nearest nodes behind at the post's ends), but
            # none through the box of a device standing in that cell: a brace through the sniper's spot made the game
            # refuse it (CS_OCCUPIED, then CS_UNSTABLE; Vanilla-3 test match 25.10.2026). A new node without any
            # brace would be a hinge in a post that carries the storeys above: then the door is not split
            braces = []
            for mid in ids[1:-1]:
                n_before = len(braces)
                for y_end in (y_top, y_floor):
                    back = [n for n, q in pos.items() if abs(q[1] - y_end) < 8 and x - 220 < q[0] < x - 60]
                    if not back:
                        continue
                    corner = max(back, key=lambda n: pos[n][0])
                    if any(_segment_hits_box(pos[mid], pos[corner], bx) for bx in boxes):
                        continue
                    braces.append((max(k0, made.get(corner, -1)), '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "backbracing" },'
                                   % (mid, self._fmt(pos[mid]), corner, self._fmt(pos[corner]))))
                if len(braces) == n_before:
                    braces = None
                    break
            # door_brace_front: no brace behind (the weapon fills its cell, Bastion's front-door sockets): the door
            # layer in front ties the new nodes instead, with background diagonals from its outer door's ends to the
            # post's ends (above and below the shot)
            brace_front = braces is None and self.cfg.get("door_brace_front") and layers and self.cfg.get("door_layers", 1) > 1
            if braces is None and not brace_front:
                self.problems.append("door of %s at x %.0f: not split (no brace clear of the devices)" % (d, x))
                continue
            appended.extend(braces or [])
            edits[k0] = lines
            if layers:
                outer.append(self.door_layers(d, x, ids[ys.index(dt)], ids[ys.index(db)], pos, k0, made, first, final,
                                              edits, appended))
            if brace_front:
                if not outer or not outer[-1]:
                    self.problems.append("door of %s at x %.0f: split without any brace (no door layer)" % (d, x))
                else:
                    lt, lb, kl = outer[-1]
                    for q, end in ((lt, top_id), (lb, bot_id)):
                        if q != end and MIN_STRUT <= math.dist(pos[q], pos[end]) <= MAX_NEW_NODE:
                            appended.append((kl, '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "backbracing" },'
                                             % (q, self._fmt(pos[q]), end, self._fmt(pos[end]))))
                    self.problems.append("door of %s at x %.0f: braced from its door layer" % (d, x))
            for k, line in enumerate(self.actions):     # later material changes of the whole post: dropped
                m = node_re.search(line)
                if k != k0 and m and frozenset((int(m.group(1)), int(m.group(2)))) == pair and "CREATE_" in line:
                    edits[k] = None
            self.problems.append("door of %s at x %.0f: y %.1f..%.1f (%.1f of %.1f)" % (d, x, dt, db, db - dt, y_floor - y_top))
        # door_layers: the outer doors of weapons one above the other tied into one column (armour from the bottom of
        # the upper door to the top of the lower one), so it rests on what is below instead of hanging on the front
        # posts (physics.py: Vanilla-3's armour between its two 20mm doors broke under the hanging layers, -1.03; tied,
        # its peak fell to 0.83, below the 0.92 without layers)
        if self.cfg.get("door_layers", 1) > 1:
            outer = [o for o in outer if o]
            for (ta, ba, ka), (tb, bb, kb) in ((u, v) for u in outer for v in outer if u is not v):
                if ta == ba or tb == bb or pos[ba][1] >= pos[tb][1] or abs(pos[ba][0] - pos[tb][0]) > 60:
                    continue
                if not MIN_STRUT <= math.dist(pos[ba], pos[tb]) <= MAX_NEW_NODE or frozenset((ba, tb)) in final:
                    continue
                if any(_point_on_segment(q, pos[ba], pos[tb]) for q in pos.values()):
                    continue
                if not self.cfg.get("door_layer_tie", True):       # 2v6-2, -5: 38.8 long, the fort's sag takes it under the game's minimum
                    continue
                appended.append((max(ka, kb), '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "%s" },'
                                 % (ba, self._fmt(pos[ba]), tb, self._fmt(pos[tb]), self.cfg.get("door_layer_floor", "armour"))))
                self.problems.append("door layers: outer doors tied (%.0f,%.0f)-(%.0f,%.0f)" % (*pos[ba], *pos[tb]))
        out = []
        for k, line in enumerate(self.actions):
            if k in edits:
                out.extend(edits[k] or [])
            else:
                out.append(line)
            out.extend(l for after, l in appended if after == k)
        self.actions = out

    def door_layers(self, d, x, top_id, bot_id, pos, k0, made, first, final, edits, appended):
        """door_layers: n doors in a row in front of a split door (DOOR_LAYER_GAP apart), so the AP sniper, which
        shoots through one door, does not reach the weapon. Each layer: armour from the last layer's door ends
        straight forward, a door between the new nodes, and a background diagonal (shots pass it) so the box does
        not fold. A vertical strut already standing MIN_STRUT..60 in front over the whole door (a woodspam post)
        is split into the door instead (its own material above and below), and a node already standing there at
        the door's top or bottom is used. A layer whose nodes would stand in rock or closer than MIN_STRUT to
        another node is left out, and the ones in front of it with it. The layer's actions go to appended, after
        the post (k0) and whatever they build on. Returns (top node, bottom node, action index) of the outermost
        door, None if no layer was built."""
        node_re = re.compile(r"OriginalNodeAId = (\d+),.*OriginalNodeBId = (\d+),")
        for nid, q in self.orig.items():
            pos.setdefault(nid, q)
        mk = lambda kind, a, b, mat: (
            '{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
            if kind == "node" else
            '{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "%s" },'
        ) % (a, self._fmt(pos[a]), b, self._fmt(pos[b]), mat)
        built, last = 1, k0
        # door_aim_whole: the strut over an outer door is background bracing, shots pass it. Armour there is the lid the
        # weapon cannot aim past, and it blocks the weapon a storey up
        top_mat = "backbracing" if d in self.cfg.get("door_aim_whole", ()) else "armour"
        for layer in range(1, self.cfg.get("door_layers", 1)):
            x0 = pos[top_id][0]
            yt, yb = pos[top_id][1], pos[bot_id][1]
            if getattr(self, "_aim_top", None):          # door_aim_up: each layer's top on the shot's line, or as
                # near it as the nodes around allow (Vanilla-8: B1's outer door ends over B2's, MIN_STRUT apart)
                y_aim, xn = self._aim_top(x0 + DOOR_LAYER_GAP), x0 + DOOR_LAYER_GAP
                # the nodes around, and those of the post column behind carried forward (the layer of the door
                # below ends there, built later)
                near_q = [q for n, q in pos.items() if n != top_id and abs(q[1] - yt) > 5]
                near_q += [(xn, q[1]) for n, q in pos.items() if n != top_id and abs(q[0] - x0) < 3]
                while y_aim < yt and any(math.dist((xn, y_aim), q) < MIN_STRUT for q in near_q):
                    y_aim += 0.5
                # door_aim_whole: the shot passes the background bracing over this door, so it only has to reach the line,
                # not the post's top (taller it takes the wind: Vanilla-8's turbines 45 % on the right)
                yt = y_aim if d in self.cfg.get("door_aim_whole", ()) else min(yt, y_aim)
                # the door below starts under this one: the armour tying the two needs a margin over MIN_STRUT, the
                # fort sags (test 5, 04.11.2026: 37.7 long, the game refused it with CS_NODESTOOCLOSE and the door layers
                # hung free; physics.py 0.69 instead of 0.60). This door ends a little above its floor instead
                below = [q[1] for q in pos.values() if abs(q[0] - xn) < 3 and q[1] > yb and q[1] - yb < MIN_LINK + 1]
                while below and min(below) - yb < MIN_LINK + 1 and yb - yt > DOOR_MIN:
                    yb -= 0.5
            after = k0
            lines = []
            post = None
            for pair, mat in final.items():
                ia, ib = tuple(pair)
                pa, pb = pos.get(ia), pos.get(ib)
                if pa is None or pb is None or first[pair] in edits:
                    continue
                if abs(pa[0] - pb[0]) < 3 and MIN_STRUT <= (pa[0] + pb[0]) / 2 - x0 <= 60                         and min(pa[1], pb[1]) <= yt + 1 and max(pa[1], pb[1]) >= yb - 1:
                    post = (pair, mat)
                    break
            if post:
                # split the post in front: its own material, door from the door's top to its bottom
                (pair, mat) = post
                up, lo = sorted(tuple(pair), key=lambda n: pos[n][1])
                xl = (pos[up][0] + pos[lo][0]) / 2
                t_ = pos[up][1] if yt - pos[up][1] < MIN_STRUT else yt
                b_ = pos[lo][1] if pos[lo][1] - yb < MIN_STRUT else yb
                ys = [pos[up][1]] + ([t_] if t_ > pos[up][1] else []) + ([b_] if b_ < pos[lo][1] else []) + [pos[lo][1]]
                ids = [up]
                for y in ys[1:-1]:
                    ids.append(self.next_id)
                    pos[self.next_id] = (xl, y)
                    self.next_id += 1
                ids.append(lo)
                mats = ["door" if y0 >= t_ - 0.01 and y1 <= b_ + 0.01 else mat for y0, y1 in zip(ys, ys[1:])]
                kp = first[pair]
                created = "CREATE_NODE" in self.actions[kp]
                src = int(node_re.search(self.actions[kp]).group(1)) if created else up
                chain = list(zip(ids, ids[1:], mats))
                if src == lo:
                    chain = [(q, p_, m_) for p_, q, m_ in reversed(chain)]
                edits[kp] = [mk("link" if n == len(chain) - 1 and not created else "node", p_, q, m_)
                             for n, (p_, q, m_) in enumerate(chain)]
                for k, line in enumerate(self.actions):     # later material changes of the whole post: dropped
                    m = node_re.search(line)
                    if k != kp and m and frozenset((int(m.group(1)), int(m.group(2)))) == pair and "CREATE_" in line:
                        edits[k] = None
                nt, nb = ids[ys.index(t_)], ids[ys.index(b_)]
                after = max(after, kp)
            else:
                # a free-standing layer; a node already at the door's top or bottom level in front is used
                # (up to 105 ahead: Vanilla-3's low 20mm, whose door ends on the floor strut of the cell in front; a
                # node at 50 would stand in the middle of that strut, so the layer takes its front end)
                # door_layer_snap (Stalactites-5): a node up to MIN_STRUT off the door's end is used as well (the aimed top
                # of C1's outer door came 23 above B2's, whose layer ends on C1's roof: the layer was left out)
                tol = MIN_STRUT if self.cfg.get("door_layer_snap") else 5

                def at(y):
                    return min((n for n, q in pos.items() if abs(q[1] - y) < tol and MIN_STRUT <= q[0] - x0 <= self.cfg.get("door_layer_reach", 105)),
                               key=lambda n: (abs(pos[n][1] - y) if tol > 5 else 0, pos[n][0]), default=None)
                nt, nb = at(yt), at(yb)
                if nt is not None and nb is not None and abs(pos[nt][0] - pos[nb][0]) > 3:
                    nt, nb = (nt, None) if pos[nt][0] < pos[nb][0] else (None, nb)
                xl = pos[nt][0] if nt is not None else pos[nb][0] if nb is not None else x0 + DOOR_LAYER_GAP
                pt, pb = (xl, yt), (xl, yb)
                new = [p_ for p_, n in ((pt, nt), (pb, nb)) if n is None]
                near = [q for n, q in pos.items() if n not in (nt, nb) and any(math.dist(p_, q) < MIN_STRUT for p_ in new)]
                # nor a new node on a strut of the plan
                near += [p_ for p_ in new for pair in final if len(pair) == 2 and final[pair] != "backbracing"
                         and _point_on_segment(p_, *(pos.get(n) for n in pair))]
                if any(self.t.inside(p_) for p_ in new) or near:
                    self.problems.append("door of %s at x %.0f: door layer %d left out (%s)"
                                         % (d, x, layer + 1, "(%.0f,%.0f) taken" % near[0] if near else "rock"))
                    break
                for n in (nt, nb):
                    if n is not None:
                        after = max(after, made.get(n, -1))
                if nt is None:
                    nt = self.next_id
                    self.next_id += 1
                    pos[nt] = pt
                    lines.append(mk("node", top_id, nt, top_mat))
                if nb is None:
                    nb = self.next_id
                    self.next_id += 1
                    pos[nb] = pb
                    lines.append(mk("node", bot_id, nb, self.cfg.get("door_layer_floor", "armour")))
                lines.append(mk("link", nt, nb, "door"))
            # the armour joining the layers (unless a strut stands there already) and the diagonal
            # door_layer_floor: the material under an outer door (2v6: solid there, it stops shots aimed down)
            for a, b, mat in ((top_id, nt, top_mat), (bot_id, nb, self.cfg.get("door_layer_floor", "armour")), (top_id, nb, "backbracing")):
                pair = frozenset((a, b))
                if pair not in final and not any(("OriginalNodeAId = %d," % a in l and "OriginalNodeBId = %d," % b in l)
                                                 or ("OriginalNodeAId = %d," % b in l and "OriginalNodeBId = %d," % a in l)
                                                 for l in lines):
                    lines.append(mk("link", a, b, mat))
            # door_layers_late: not before the plan's ("mark", ["door_layers"]) step (Bastion: the opening has no metal)
            mark = next((k for k, l in enumerate(self.actions) if l == "-- MARK door_layers"), None)
            if self.cfg.get("door_layers_late") and mark is not None:
                after = max(after, mark)
            appended.extend((after, l) for l in lines)
            last = after
            top_id, bot_id = nt, nb
            built += 1
        if built > 1:
            self.problems.append("door of %s at x %.0f: %d door layers" % (d, x, built))
        return (top_id, bot_id, last) if built > 1 else None

    def clear_fire_lines(self):
        """Every strut the plan builds that would block a weapon becomes background bracing (clear_fire_lines);
        the modules' weapons count too (appended: every plan strut counts as built before them; struts built
        after one hold its module back instead, module_requires)."""
        self.actions = clear_fire_lines(self.actions, [ln for m in getattr(self, "modules", []) for ln in m["lines"]])

    def woodspams(self):
        """woodspam: one region {wall_x, layers, rows, base, material, outside} or a list of them (plan step
        "woodspam" builds all, "woodspam:<k>" region k)."""
        ws = self.cfg.get("woodspam")
        return [] if not ws else (ws if isinstance(ws, list) else [ws])

    def finalise_woodspam(self):
        for ws in self.woodspams():
            self.finalise_woodspam_region(ws)

    def finalise_woodspam_region(self, ws):
        """Give every woodspam strut the material of its storey in the finished fort (a storey may get
        its weapon after the first woodspam pass) and build each strut only once."""
        import re
        xs = {round(x) for x in ws["layers"]}
        rows = sorted(ws["rows"])
        band = {y: self.ws_band_mat(y, ws) for y in rows}
        def mat_for(ya, yb):
            lo, hi = min(ya, yb), max(ya, yb)
            if lo == hi:                                    # horizontal at a row: background if a neighbour is
                k = rows.index(round(lo)) if round(lo) in rows else -1
                mats = [band.get(round(lo))] + ([band[rows[k - 1]]] if k > 0 else [])
                return "backbracing" if "backbracing" in mats else mats[0]
            top = max([y for y in rows if y <= lo + 3] or rows[:1])     # starting-fort nodes sit a few units off
            return band[top]
        seen, out = set(), []
        for line in self.actions:
            pts = [(float(x), float(y)) for x, y in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
            ids = re.findall(r"OriginalNode[AB]Id = (\d+)", line)
            is_ws = ("CREATE_LINK" in line or "CREATE_NODE" in line) and len(pts) >= 2 and any(round(p[0]) in xs for p in pts[:2]) \
                and all(rows[0] - 3 <= p[1] <= rows[-1] + 3 for p in pts[:2])
            if is_ws:
                pair = frozenset(ids)
                if pair in seen:
                    continue                                # already built (maybe in the other material)
                seen.add(pair)
                line = re.sub(r'MaterialSaveName = "\w+"', 'MaterialSaveName = "%s"' % mat_for(pts[0][1], pts[1][1]), line)
            out.append(line)
        self.actions = out

    def add(self, step, dev):
        if step == "struts":
            # ("struts", [(point A, point B, material), ...]): one extra strut each (e.g. a shield in front of a roof
            # weapon, or a long brace across the starting fort); A must stand (a grid node or one of the starting
            # fort's), B is created from A if no node is there yet
            pa, pb, mat = dev
            ka = self.node_at(pa, tol=5) or self.orig_node_at(pa)
            if ka is None or self.nodes[ka][0] not in self.built_nodes:
                self.problems.append("strut from (%d,%d): node not built" % tuple(pa))
                return
            kb = self.node_at(pb, tol=5) or self.orig_node_at(pb)
            if kb is None:
                self.ws_node(("strut",) + tuple(pb), tuple(pb), ka, mat)
            elif self.nodes[kb][0] not in self.built_nodes:
                # a grid point outside the built cells (Stalactites-5: B1's wood layers at x -2268): created from A
                if not (self.cfg.get("struts_grid_create") and self.ws_node(kb, tuple(self.nodes[kb][1]), ka, mat)):
                    self.problems.append("strut to (%d,%d): node not built" % tuple(pb))
            else:
                self.link(ka, kb, mat)
            return
        if step == "device_on":
            # ("device_on", [(node A, node B, LinkT, device), ...]): a device on an explicit strut, its upgrade the same
            # way (Vanilla-8's fifth turbine, where the eco step finds no place)
            pa, pb, t, d = dev
            # a starting-fort node outside the grid too (Stalactites-5: the reactor's floor 154-155; a grid point
            # lies there, never built)
            built = lambda k: k is not None and self.nodes[k][0] in self.built_nodes
            ka, kb = self.node_at(pa, tol=5), self.node_at(pb, tol=5)
            ka = ka if built(ka) else (self.orig_node_at(pa) or ka)
            kb = kb if built(kb) else (self.orig_node_at(pb) or kb)
            if not ka or not kb or self.nodes[ka][0] not in self.built_nodes or self.nodes[kb][0] not in self.built_nodes:
                self.problems.append("device_on %s: nodes not built" % d)
                return
            a, b = self.nodes[ka], self.nodes[kb]
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, d))
            self.placed.append((d, a[1], b[1], t, ("slot", ka, kb)))
            return
        if step == "mark":
            # ("mark", ["door_layers"]): a marker line (removed at the end of generate); door_layers_late builds the
            # door layers no earlier than here
            self.actions.append("-- MARK %s" % dev)
            return
        if step == "build":
            # ("build", [(left x, floor y[, device]), ...]): a cell and the cells on its way, no device yet (a slot a
            # module fills); with a device the cell is built for it (its door, background diagonals) and the
            # device's module takes it (weapon_cells)
            rows = self.cfg["rows"]
            c = next((c for c in sorted(self.all_cells) if abs(self.cell_x(c)[0] - dev[0]) < 2 and rows[c[1] + 1] == dev[1]), None)
            if c is not None and len(dev) > 2:
                self.devices[c] = dev[2]
                self.slot_cells[c] = dev[2]
            if c is None or not self.build_cell_path(c):
                self.problems.append("cell at x %d, floor %d not built" % tuple(dev[:2]))
            return
        if step == "ground":
            # ("ground", [(device, (x, y)), ...]): a device on the ground at a fixed spot (swarm launchers: missileinv
            # hangs from a cave roof), upgraded like a mine
            name, p = dev
            need = self.prereq(name)
            if need and need not in self.tech_done:
                self.problems.append("%s without %s - moved forward" % (name, need))
                self.add("tech", need)
            self.actions.append('{ Type = CREATE_DEVICE, GroundPosition = { %s }, LinkT = 1.57, DeviceSaveName = "%s" },'
                                % (self._fmt(p), name))
            self.placed.append((name, p, p, 0, None))
            return
        if step == "device":
            # ("device", [(device, point A, point B, LinkT), ...]): a device on the strut A-B (both nodes built, the
            # strut is linked if it is not there yet), e.g. sandbags behind a portal
            name, pa, pb, t = dev
            ka = self.node_at(pa, tol=5) or self.orig_node_at(pa)
            kb = self.node_at(pb, tol=5) or self.orig_node_at(pb)
            if ka is None or kb is None or self.nodes[ka][0] not in self.built_nodes or self.nodes[kb][0] not in self.built_nodes:
                self.problems.append("%s on (%d,%d)-(%d,%d): node not built" % ((name,) + tuple(pa) + tuple(pb)))
                return
            if frozenset((self.nodes[ka][0], self.nodes[kb][0])) not in self.links:
                self.link(ka, kb, "bracing")
            a, b = self.nodes[ka], self.nodes[kb]
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, name))
            self.placed.append((name, a[1], b[1], t, None))
            return
        if step == "connect":
            # ("connect", [(A, B, destination A, destination B), ...]): connects the portal strut A-B to the portal
            # strut destination A-B (CONNECT, the game's ConnectPortals; the base AI rebuilds it with the struts)
            ids = []
            for q in dev:
                k = self.node_at(q, tol=5) or self.orig_node_at(q)
                if k is None or self.nodes[k][0] not in self.built_nodes:
                    self.problems.append("portal node (%d,%d) not built" % tuple(q))
                    return
                ids.append(self.nodes[k][0])
            self.actions.append('{ Type = CONNECT, OriginalNodeAId = %d, OriginalNodeBId = %d, OriginalNodeAIdDest = %d, OriginalNodeBIdDest = %d },'
                                % tuple(ids))
            return
        need = self.prereq(dev)
        if need and need not in self.tech_done and dev not in UPGRADE_OF:
            self.problems.append("%s without %s - moved forward" % (dev, need))
            self.add("tech", need)
        if step == "upgrades":
            base = UPGRADE_OF[dev]
            if "upgrade" not in self.tech_done:
                self.add("tech", "upgrade")
            for (d, a, b, t, c) in self.placed:
                # a minigun needs a line of fire to the enemy fort (the player, 30.10.2026): a machine gun with another
                # weapon in front of it in its row stays a machine gun (anti-air), the next one or the starting fort's
                # machine gun is upgraded instead
                if d == base and dev == "minigun" and c is not None and self.weapon_in_front((a, b, t)):
                    continue
                if d == base:
                    self.placed.remove((d, a, b, t, c))
                    if c is None:       # upgrade ground mine
                        self.actions.append('{ Type = CREATE_DEVICE, GroundPosition = { %s }, LinkT = 1.57, DeviceSaveName = "%s" },'
                                            % (self._fmt(a), dev))
                        self.placed.append((dev, a, b, t, None))
                        return
                    if c[0] == "roof":
                        self.place_on_roof(c[1:], dev, t)
                    elif c[0] == "slot":            # mortar_slots: the exact strut (maybe half a split edge)
                        na, nb = self.nodes[c[1]], self.nodes[c[2]]
                        self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                            % (na[0], self._fmt(na[1]), nb[0], self._fmt(nb[1]), t, dev))
                        self.placed.append((dev, na[1], nb[1], t, c))
                    else:
                        self.devices[c] = dev
                        self.place_on_floor(c, dev, t)
                    return
            # a device of the starting fort (orig_devices), each upgraded once (the AI upgrades whatever stands on the strut)
            done = self.__dict__.setdefault("orig_upgraded", set())
            for k, (pa, pb, d, *lt) in enumerate(self.cfg.get("orig_devices", [])):
                ka, kb = self.node_at(pa) or self.orig_node_at(pa), self.node_at(pb) or self.orig_node_at(pb)
                if d == base and k not in done and ka and kb:
                    done.add(k)
                    na, nb = self.nodes[ka], self.nodes[kb]
                    t = lt[0] if lt else 0.5
                    self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                        % (na[0], self._fmt(na[1]), nb[0], self._fmt(nb[1]), t, dev))
                    return
            self.problems.append("no %s to upgrade to %s" % (base, dev))
            return
        if dev.startswith("sell:"):
            return self.sell_orig(dev[5:])
        if dev == "mine":
            return self.add_mine()
        if dev == "rebrace":
            return self.rebrace()
        if dev == "turbine":
            c = self.choose_turbine_floor() if self.cfg.get("turbine_floor_y") is not None else None
            if c is not None and self.build_cell_path(c):
                # turbine gallery: a row of turbines on the floor of one open storey (like big vanilla
                # forts), so roofs stay free for mortars; turbine_floor_t: their LinkT (spacing to other devices)
                self.devices[c] = dev
                self.place_on_floor(c, dev, self.cfg.get("turbine_floor_t", 0.5))
                return
            c = self.choose_turbine_roof()
            if c is None or not self.build_cell_path(c):
                self.problems.append("no roof slot for turbine")
                return
            ts = self.cfg.get("roof_turbine_t", [0.5])
            n = self.roof_count.get(c, 0)
            self.roof_count[c] = n + 1
            self.roof_device[c] = dev
            i, j = c
            self.link((i, j), (i + 1, j), "bracing")
            self.place_on_roof(c, dev, ts[n])
            return
        if step == "tech":
            if dev in self.tech_done:
                return
            self.support_covers()
            for (pa, pb, t) in self.tech_slots.get(dev, []):
                ia, ib = self.node_at(pa), self.node_at(pb)
                if ia and ib:
                    c = (ia[0], ia[1] - 1)
                    if c in self.devices:
                        continue
                    self.devices[c] = dev
                    self.devices[(c[0] + 1, c[1])] = dev + "+"   # second half of the cell occupied
                    if self.cfg.get("tech_spill") and t <= 0.1 and (c[0] - 1, c[1]) not in self.devices:
                        self.devices[(c[0] - 1, c[1])] = dev + "+"   # device at the left link end extends to the left
                    if c in self.all_cells:
                        self.build_cell_path(c)
                    if self.ensure_node(ia) is None or self.ensure_node(ib) is None:
                        continue
                    self.link(ia, ib, "bracing")
                    # (what stays open is reported by rules.tech_hidden in main())
                    self.cover_tech(dev, ia, ib, t)
                    for pa_, pb_, mat in self.cfg.get("tech_cover", {}).get(dev, []):
                        self.cover_strut(pa_, pb_, mat)
                    a, b = self.nodes[ia], self.nodes[ib]
                    self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "%s" },'
                                        % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t, dev))
                    self.placed.append((dev, a[1], b[1], t, c))
                    self.tech_done.add(dev)
                    return
            self.problems.append("no room for %s" % dev)
            return
        if dev in ("battery", "store"):
            if self.cfg.get("use_eco_slots") and self.place_eco_slot(dev):
                return
            c = self.choose_eco_cell(dev)
            if c is None or not self.build_cell_path(c):
                self.problems.append("no room for %s" % dev)
                return
            self.devices[c] = dev
            self.place_on_floor(c, dev)
            return
        if dev == "woodspam":
            return self.add_woodspam()
        if dev.startswith("woodspam:"):
            return self.add_woodspam(int(dev[9:]))
        if dev == "sandbags":
            # sandbags at the front of the turbine row (shield the turbines, like big vanilla forts); sandbag_slots:
            # [(slot, LinkT)] in the (first) split cell, or [(split cell index, slot, LinkT)]
            slots = self.cfg.get("sandbag_slots", [])
            # only the split cells' own (a device_on sandbag elsewhere is no slot: Stalactites-5's pair behind B1)
            n = sum(1 for p in self.placed if p[0] == "sandbags" and not (isinstance(p[4], tuple) and p[4][:1] == ("slot",)))
            if n >= len(slots):
                self.problems.append("no room for sandbags")
                return
            k, slot, t = (0,) + tuple(slots[n]) if len(slots[n]) == 2 else slots[n]
            c = next((c for c in sorted(self.all_cells) if self.split_index(c) == k), None)
            if c is None or not self.build_cell_path(c):
                self.problems.append("no room for sandbags")
                return
            a, b = (self.nodes[q] for q in self.split_slots[c][slot])
            self.actions.append('{ Type = CREATE_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, LinkT = %.2f, DeviceSaveName = "sandbags" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), t))
            self.placed.append(("sandbags", a[1], b[1], t, c))
            return
        # Weapons: lobbed ones (not roof weapons) take their mortar_slots before a weapon slot (Abyss-2: the nest's
        # mortars before the tower-top slot)
        if dev in LOBBED_WEAPONS and dev not in self.variant.get("roof_weapons", ()) and self.mortar_slot(dev):
            return
        if self.weapon_strut(dev) or self.weapon_slot(dev):
            return
        roof = self.choose_weapon_roof(dev) if dev in self.variant.get("roof_weapons", ()) else None
        if roof is None and dev in LOBBED_WEAPONS and dev in self.variant.get("roof_weapons", ()):
            self.problems.append("no roof for %s" % dev)
            return
        if roof is not None:
            c = roof
            if not self.build_cell_path(c):
                self.problems.append("no roof for %s" % dev)
                return
            self.roof_count[c] = 99            # no turbine beside it on this roof
            self.roof_device[c] = dev
            i, j = c
            self.link((i, j), (i + 1, j), "bracing")
            self.place_on_roof(c, dev)
            return
        if dev in LOBBED_WEAPONS and self.mortar_slot(dev):
            return
        lst = self.reserved.get(dev)
        c = lst.pop(0) if lst else None
        if c is None:
            c = self.choose_weapon_cell(dev)
        if c is None:
            self.problems.append("no room for %s" % dev)
            return
        self.devices[c] = dev
        if dev in LARGE:
            self.mark_large(c, dev)
        if not self.build_cell_path(c):
            if self.variant.get("reserve_tall"):
                del self.devices[c]        # not reachable yet: leave the cell to a later device
            return
        # a large weapon's fire lane (the cells ahead of it, with the door in the front wall) before the weapon: built
        # later, the Vanilla-5 laser stood in an open cell for minutes and was sniped before it was finished
        # (test match 25.10.2026)
        if dev in LARGE and self.cfg.get("large_cells"):
            k = c[0] + 1
            while self.devices.get((k, c[1])) == "lane":
                self.build_cell_path((k, c[1]))
                k += 1
        # reset front/roof after the weapon choice (door instead of armour)
        i, j = c
        if self.is_front(c):
            self.link((i + 1, j), (i + 1, j + 1), self.edge_material(c, "right"))
        if dev in LOBBED_WEAPONS and self.is_top(c):
            self.link((i, j), (i + 1, j), "door")
        # sniper_t: LinkT of snipers (e.g. further back, so a split door's brace clears its box)
        t = self.weapon_t_at.get(c, self.cfg.get("sniper_t", 0.5) if dev in ("sniper", "sniper2") else 0.5)
        self.place_on_floor(c, dev, self.large_t(c) if dev in LARGE else t)
        if dev in LARGE and self.cfg.get("crossbrace_large"):
            self.brace_below(c)

    def ws_band_mat(self, y_top, ws):
        """Woodspam material in front of the wall cell whose top is y_top: background bracing in front of
        direct-fire weapons (they must shoot through it, MinFireClearance; they get a metal door instead)
        and in turbine rows (wind), foreground bracing elsewhere, where it only protects."""
        for c in self.all_cells:
            if abs(self.cell_x(c)[1] - ws["wall_x"]) < 1 and self.cfg["rows"][c[1]] == y_top:
                dev = self.devices.get(c)
                if dev in DIRECT_WEAPONS or dev in ("reserved", "lane") or self.in_turbine_row(c):
                    return "backbracing"
                return ws.get("material", "bracing")
        # no grid cell behind this band (e.g. the starting fort's prow, a keep-out zone): "outside" (default
        # background bracing), or {band top y: material}
        out = ws.get("outside", "backbracing")
        return out.get(y_top, "backbracing") if isinstance(out, dict) else out

    def ws_node(self, key, p, src_key, mat):
        """Woodspam node: created from src_key (already built) unless it exists. A node on the rock surface (within 1)
        is a foundation (Abyss-2's wall anchors from the "struts" step)."""
        if key not in self.nodes:
            self.nodes[key] = (None, p, "found" if self.t.nearest_surface(p)[1] < 1 else "new")
        nid, p, _ = self.node(key)
        if nid in self.built_nodes:
            return True
        src = self.nodes[src_key]
        if src[0] not in self.built_nodes:
            return False
        self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "%s" },'
                            % (src[0], self._fmt(src[1]), nid, self._fmt(p), mat))
        self.built_nodes.add(nid)
        self.note_node(src[0], nid, self.nodes[key][2])
        self.links[frozenset((src[0], nid))] = mat
        return True

    def add_woodspam(self, k=None):
        regions = self.woodspams()
        for ws in (regions if k is None else regions[k:k + 1]):
            self.add_woodspam_region(ws)

    def add_woodspam_region(self, ws):
        """Woodspam: cheap, dense wooden layers in front of the weapon column's door wall, which
        take the hits before the metal (cheap to build and repair). Layers ~40 apart (struts must be
        at least 37.5 long). Material per storey (ws_band_mat). Idempotent: a later call completes
        storeys built since and updates materials of storeys that got a weapon in the meantime."""
        wall = {y: self.node_at((ws["wall_x"], y), tol=5) or self.orig_node_at((ws["wall_x"], y), tol=5) for y in ws["rows"]}
        rows = [y for y in sorted(ws["rows"]) if wall[y] and self.nodes[wall[y]][0] in self.built_nodes]
        if not rows:
            self.problems.append("woodspam: door wall not built yet")
            return
        band = {y: self.ws_band_mat(y, ws) for y in rows}      # storey below row y (top = y)
        def row_mat(y):                                         # horizontal at row y: between two storeys
            k = rows.index(y)
            mats = [band[y]] + ([band[rows[k - 1]]] if k > 0 else [])
            return "backbracing" if "backbracing" in mats else mats[0]
        cols = [None] + list(ws["layers"])
        key = lambda x, y: wall[y] if x is None else ("ws", x, y)
        for y in rows:                       # nodes, each from its neighbour towards the wall
            for a, b in zip(cols, cols[1:]):
                if self.ws_node(key(b, y), (b, y), key(a, y), row_mat(y)):
                    self.link(key(a, y), key(b, y), row_mat(y))
        # posts and X-diagonals per storey; pattern "tri": one diagonal per cell, alternating (triangles, like a
        # player's large-cell woodspam: as rigid, fewer struts and less weight)
        tri = ws.get("pattern") == "tri"
        for s, (y0, y1) in enumerate(zip(rows, rows[1:])):
            m = band[y0]
            for k, (a, b) in enumerate(zip(cols, cols[1:])):
                self.link(key(b, y0), key(b, y1), m)
                if not tri or (s + k) % 2 == 0:
                    self.link(key(a, y0), key(b, y1), m)
                if not tri or (s + k) % 2 == 1:
                    self.link(key(b, y0), key(a, y1), m)
        # down to the storey below (the prow's top nodes), crossed like the storeys above
        m = band[rows[-1]]
        for k, (x, base) in enumerate(zip(ws["layers"], ws.get("base", []))):
            ij = self.node_at(base, tol=5) or self.orig_node_at(base)
            if ij and self.nodes[ij][0] in self.built_nodes:
                self.link(key(x, rows[-1]), ij, m)
                self.link(key(cols[k], rows[-1]), ij, m)

    def sell_orig(self, dev):
        """Plan step "sell:<device>": sell a device of the starting fort (orig_devices) with DESTROY_DEVICE, as the
        game's Abyss-1 sells its sandbags; its cell becomes a fire lane ("lane": no device, door in front,
        background diagonals), e.g. for a weapon behind it."""
        for k, (pa, pb, d, *_) in enumerate(self.cfg.get("orig_devices", [])):
            ia, ib = self.node_at(pa), self.node_at(pb)
            if d != dev or not ia or not ib:
                continue
            self.__dict__.setdefault("orig_upgraded", set()).add(k)     # sold: no later upgrade builds it back
            a, b = self.nodes[ia], self.nodes[ib]
            self.actions.append('{ Type = DESTROY_DEVICE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, PosB = { %s }, DeviceSaveName = "%s" },'
                                % (a[0], self._fmt(a[1]), b[0], self._fmt(b[1]), dev))
            if isinstance(ia[0], int) and isinstance(ib[0], int):      # a grid strut (not the fort's own face)
                c = (min(ia[0], ib[0]), ia[1] - 1)
                if c in self.all_cells:
                    self.devices[c] = "lane"
            return
        self.problems.append("no %s of the starting fort to sell" % dev)

    def rebrace(self):
        """rebrace_after_mine: starting-fort struts rebuilt as wood bracing (the game swaps the material and refunds
        the metal); after the first mine, or earlier as the plan step "rebrace"."""
        if getattr(self, "rebraced", False):
            return
        self.rebraced = True
        for ia, ib in self.cfg.get("rebrace_after_mine", []):
            pa, pb = self.orig[ia], self.orig[ib]
            self.actions.append('{ Type = CREATE_LINK, OriginalNodeAId = %d, PosA = {%s }, OriginalNodeBId = %d, PosB = { %s }, MaterialSaveName = "bracing" },'
                                % (ia, self._fmt(pa), ib, self._fmt(pb)))
            self.links[frozenset((ia, ib))] = "bracing"

    def add_mine(self):
        spots = self.cfg["mines"]
        while self.mines_done < len(spots):
            m = spots[self.mines_done]
            self.mines_done += 1
            ok = True
            if "chain" in m:
                prev = None
                for p in m["chain"]:
                    # a node of the starting fort off the grid counts too (Abyss-2: its wall node (-2100, 500) with the
                    # grid's row at 550)
                    ij = self.node_at(p) or self.orig_node_at(p)
                    if ij is None:
                        # additional node outside the grid
                        ij = ("x",) + p
                        self.nodes[ij] = (None, p, "found")
                    nid = self.node(ij)[0]
                    if nid not in self.built_nodes:
                        if prev is None:
                            ok = False
                            break
                        src = self.nodes[prev]
                        self.actions.append('{ Type = CREATE_NODE, OriginalNodeAId = %d, PosA = { %s }, OriginalNodeBId = %d, NewNodePos = { %s }, MaterialSaveName = "bracing" },'
                                            % (src[0], self._fmt(src[1]), nid, self._fmt(self.nodes[ij][1])))
                        self.built_nodes.add(nid)
                        self.note_node(src[0], nid, self.nodes[ij][2])
                    prev = ij
            for p in m.get("needs", []):
                ij = self.node_at(p)
                if ij is None:
                    ok = False
                    break
                # build the cell above the foundation
                cell = None
                for c in sorted(self.all_cells):
                    if ij in ((c[0], c[1] + 1), (c[0] + 1, c[1] + 1)):
                        cell = c
                        break
                if cell is None or not self.build_cell_path(cell):
                    ok = False
                    break
            if ok:
                g = m["ground"]
                self.actions.append('{ Type = CREATE_DEVICE, GroundPosition = { %s }, LinkT = 1.57, DeviceSaveName = "mine" },' % self._fmt(g))
                self.placed.append(("mine", g, g, 0, None))
                if self.mines_done == 1:
                    self.rebrace()
                return
        self.problems.append("no mine site left")

    def fit_weapon_bodies(self):
        """No armour or door in a weapon's body (the player, 02.11.2026: placing a weapon recesses only wood bracing,
        metal there blocks it, CS_UNSTABLE; the Stalactites probe confirmed it). A weapon with metal in its body
        (rules.py's check, METAL_CLEARANCE included) slides back on its strut, away from the enemy, to the first LinkT
        (steps of 0.01) where its body is clear; an upgrade on the same strut moves with it. Runs last, on the
        final plan: struts built after the weapon count too (they would block its rebuild)."""
        parsed = parse_lines(self.actions)
        pos, links, devices, _ = rules.build_state(parsed)
        new_t = {}
        for name, ia, ib, t, pair, k in devices:
            if name not in rules.WEAPONS or pair in new_t or ia not in pos or ib not in pos:
                continue
            a, b = pos[ia], pos[ib]

            def blocked(tt):
                p = (a[0] + (b[0] - a[0]) * tt, a[1] + (b[1] - a[1]) * tt)
                return any(m in rules.METAL and pr != pair and x in pos and y in pos
                           and rules.body_overlaps(name, p, pos[x], pos[y], 1, -rules.METAL_CLEARANCE)
                           for pr, (m, x, y, kk) in links.items())
            if not blocked(t):
                continue
            step = -0.01 if b[0] > a[0] else 0.01           # away from the enemy (team 1 frame: enemy to the right)
            tt = round(t, 2)
            while 0 <= tt <= 1 and blocked(tt):
                tt = round(tt + step, 2)
            if 0 <= tt <= 1:
                new_t[pair] = tt
                self.problems.append("%s at (%d,%d): LinkT %.2f -> %.2f, metal out of its body"
                                     % (name, round(a[0] + (b[0] - a[0]) * t), round(a[1]), t, tt))
            else:
                self.problems.append("%s at (%d,%d): metal in its body at every LinkT" % (name, round(a[0]), round(a[1])))
        if not new_t:
            return
        for k, (line, act) in enumerate(zip(self.actions, parsed)):
            if act["Type"] == "CREATE_DEVICE":
                pr = frozenset((act.get("OriginalNodeAId"), act.get("OriginalNodeBId")))
                if pr in new_t:
                    self.actions[k] = re.sub(r"LinkT = -?[\d.]+", "LinkT = %.2f" % new_t[pr], line)

    # --- Validation and output
    def validate(self):
        errors = []
        built = set(self.orig) | set(self.cfg.get("spr_nodes", {}))
        pos = dict(self.orig)
        pos.update(self.cfg.get("spr_nodes", {}))
        import re
        for k, line in enumerate(self.actions):
            m = re.search(r"Type = (\w+)", line).group(1)
            ids = [int(x) for x in re.findall(r"OriginalNode[AB]Id = (\d+)", line)]
            pts = [(float(a), float(b)) for a, b in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
            if m == "CREATE_NODE":
                if len(pts) >= 2 and math.dist(pts[0], pts[1]) > MAX_NEW_NODE + 1:
                    errors.append("action %d: new node too far from its source (%.0f)" % (k, math.dist(pts[0], pts[1])))
                if ids[0] not in built:
                    errors.append("action %d: node %d is created from unbuilt node %d" % (k, ids[1], ids[0]))
                built.add(ids[1])
                pos[ids[1]] = pts[1]
            elif m in ("CREATE_LINK", "CREATE_DEVICE") and ids:
                for x in ids:
                    if x not in built:
                        errors.append("action %d: node %d not built yet" % (k, x))
            if len(pts) >= 2 and m in ("CREATE_NODE", "CREATE_LINK"):
                L = math.dist(pts[0], pts[1])
                # long_struts [(A, B)]: struts the game allows up to its own limit (StandardMaxLinkLength 218), e.g. a
                # brace players build across two storeys of the starting fort: 218.7 between the plan's recorded node
                # positions, 217-218 in the game, where the player built it in three matches)
                long_ok = any({(round(pts[0][0]), round(pts[0][1])), (round(pts[1][0]), round(pts[1][1]))}
                              == {tuple(map(round, a)), tuple(map(round, b))} for a, b in self.cfg.get("long_struts", []))
                if L > (GAME_MAX_LINK + 1 if long_ok else MAX_LINK + 1):
                    errors.append("action %d: link too long (%.0f)" % (k, L))
                if not self.t.segment_clear(pts[0], pts[1]):
                    errors.append("action %d: link passes through rock" % k)
        for nid, p in pos.items():
            if nid >= 10000 and self.t.inside((p[0], p[1] - 3)) and self.t.inside((p[0] + 3, p[1])):
                errors.append("node %d lies in rock" % nid)
        # ceiling {"nodes": y, "devices": y}: nothing above these heights (2v6 Vanilla: the next fort stands above)
        ceil = self.cfg.get("ceiling")
        if ceil:
            for nid, p in pos.items():
                if nid >= 10000 and p[1] < ceil["nodes"] - 0.5:
                    errors.append("node %d at (%d,%d) above the ceiling %d" % (nid, p[0], p[1], ceil["nodes"]))
            for k, line in enumerate(self.actions):
                if "CREATE_DEVICE" not in line:
                    continue
                pts = [(float(a), float(b)) for a, b in re.findall(r"x = (-?[\d.]+), y = (-?[\d.]+)", line)]
                dev = line.split('DeviceSaveName = "')[1].split('"')[0]
                t = float(re.search(r"LinkT = (-?[\d.]+)", line).group(1)) if "LinkT" in line else 0.5
                y = pts[0][1] + t * (pts[1][1] - pts[0][1]) if len(pts) >= 2 else pts[0][1]
                top = y - rules.BOX_TOP.get(dev, 127)
                if top < ceil["devices"] - 0.5:
                    errors.append("action %d: %s reaches y %d, above the ceiling %d" % (k, dev, top, ceil["devices"]))
        clear = self.cfg.get("rock_clear")
        if clear:
            found = {v[0] for v in self.nodes.values() if v[2] == "found"}
            for nid, p in pos.items():
                if nid >= 10000 and nid not in found and self.t.nearest_surface(p)[1] < clear - 0.5:
                    errors.append("node %d at (%d,%d) only %.0f from the rock (rock_clear %d)"
                                  % (nid, p[0], p[1], self.t.nearest_surface(p)[1], clear))
        # every cell is built only after the cells that hold it up (a tech device's cover hangs on its neighbours
        # until right after the device)
        done = set(self.orig_cells)
        for c in getattr(self, "build_order", []):
            missing = getattr(self, "deps", {}).get(c, set()) - done
            if missing and c not in getattr(self, "cover_cells", ()):
                errors.append("cell %s built before its support %s" % (c, sorted(missing)))
            done.add(c)
        # the tech a module builds counts: its trigger waits for it
        seen = {d for m_ in getattr(self, "modules", []) for ln in m_.get("lines", [])
                for d in re.findall(r'DeviceSaveName = "(\w+)"', ln) if d in TECH}
        for line in self.actions:
            m = re.search(r'DeviceSaveName = "(\w+)"', line)
            if m:
                d = m.group(1)
                if self.prereq(d) and self.prereq(d) not in seen:
                    errors.append("%s built before %s" % (d, self.prereq(d)))
                seen.add(d)
        return errors

    def write(self, path, title):
        # header exactly like recorded plans (the AI relies on these line numbers)
        head = ("-- Fort recorded for AI replay\n"
                "CREATE_NODE = 1\nDESTROY_NODE = 2\nCREATE_LINK = 3\nDESTROY_LINK = 4\nCREATE_DEVICE = 5\nDESTROY_DEVICE = 6\n")
        tail = "-- Generated by Claude AI (.dev/tools/fortgen/gen_fort.py): %s\n" % title
        # retire: {device: seconds}, the AI sells such a weapon once it has declined to fire that long (ai.lua)
        retire = self.variant.get("retire")
        if retire:
            tail += "FortRetire = { %s }\n" % ", ".join("%s = %d" % kv for kv in sorted(retire.items()))
        tail += format_sockets(self.variant.get("sockets"), self.variant.get("zones"), getattr(self, "socket_loadouts", {}),
                               lambda d: self.prereq(d), self.variant.get("front_strip"))
        tail += format_door_trim(getattr(self, "door_trim", None))
        with open(path, "w", encoding="ascii", newline="\r\n") as f:
            f.write(head + self.cfg["header"] + "\n\nFort =\n{\n" + "\n".join(self.actions) + "\n}\n" + tail
                    + format_modules(getattr(self, "modules", [])))


def format_door_trim(trim):
    """FortDoorTrim after FortSockets: per socket the barrel's floor point and the door segments in front of it, plan
    coordinates and the plan's node ids (gen_hang.door_columns, ai.lua CAI_DoorTrim: the nodes have moved ~30 by the
    time a weapon stands, more than a search by position finds)."""
    if not trim:
        return ""
    return "FortDoorTrim =\n{\n" + "".join(
        '{ Socket = "%s", Pivot = { x = %.2f, y = %.2f }, Segs = { %s } },\n'
        % (t["socket"], t["pivot"][0], t["pivot"][1],
           ", ".join("{ %.2f, %.2f, %.2f, %.2f, %d, %d }" % (s[0] + s[1] + s[2:4]) for s in t["segs"])) for t in trim) + "}\n"


def format_sockets(sockets, zones, loadouts=None, prereq=None, strip=None):
    """FortSockets and FortZones (Bastion, .dev/docs/bastion-plan.md) after the Fort table, in plan coordinates (team 1):
    a socket is a weapon place the modules fill (Kind direct or lobbed, Cell = left x and floor y of its cell, Default =
    the plan's first weapon there, Loadouts = the weapons checked to fit there, in order, Needs = their tech); a zone
    is a box of the fort whose damage the AI tracks and reinforces."""
    out = ""
    if sockets:
        loadouts = loadouts or {}
        def extra(s):
            lo = loadouts.get(s["name"])
            if not lo:
                return ""
            needs = {d: prereq(d) for d in lo if prereq and prereq(d)}
            up = [d for d in s.get("upgrade", []) if d in lo]
            return ', Loadouts = { %s }, Needs = { %s }%s' % (
                ", ".join('"%s"' % d for d in lo), ", ".join('%s = "%s"' % kv for kv in sorted(needs.items())),
                ', Upgrade = { %s }, Rank = %d' % (", ".join('"%s"' % d for d in up), s.get("rank", 1)) if up else "")
        out += "FortSockets =\n{\n" + "".join(
            '{ Name = "%s", Kind = "%s", Cell = { x = %d, y = %d }, Default = "%s"%s },\n'
            % (s["name"], s["kind"], s["cell"][0], s["cell"][1], s.get("default", ""), extra(s)) for s in sockets) + "}\n"
    if strip:
        out += "FortStrip = { %s }\n" % ", ".join("{ %.2f, %.2f, %.2f, %.2f }" % (a + b) for a, b in strip)
    if zones:
        out += "FortZones =\n{\n" + "".join(
            '{ Name = "%s", Box = { x0 = %d, x1 = %d, y0 = %d, y1 = %d } },\n' % ((z["name"],) + tuple(z["box"]))
            for z in zones) + "}\n"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", required=True, help="data/maps folder")
    ap.add_argument("--map", default="Abyss")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start-number", type=int, default=2)
    args = ap.parse_args()
    cfg = MAPS[args.map]
    mdir = os.path.join(args.maps, args.map)
    data_dir = os.path.dirname(os.path.abspath(args.maps))
    fwe_dir = os.path.join(data_dir, cfg["fwe_dir"]) if cfg.get("fwe_dir") else mdir
    _, blocks = read_blocks(os.path.join(fwe_dir, cfg["fwe"]))
    polys = [pts for flag, pts in blocks if flag >= 0 or (cfg.get("solid_minus1") and flag == -1)]
    fr = cfg.get("fwe_frame")
    if fr:      # the map's terrain moved into the plan frame (a fort that is not where the base plan was recorded)
        px, py = fr["plan_anchor"]
        # anchors [((x, y), mirror)]: several forts of the map laid over each other (the plan must fit each of them)
        anchors = fr.get("anchors") or [(fr["anchor"], fr.get("mirror", False))]
        polys = [[(px + (-1 if mirror else 1) * (x - ax), py + y - ay) for x, y in pts]
                 for (ax, ay), mirror in anchors for pts in polys]
    terrain = Terrain(polys)
    plan_dir = os.path.join(os.path.dirname(os.path.abspath(args.maps)), cfg["plan_dir"]) if cfg.get("plan_dir") else mdir
    _, base = parse_plan(os.path.join(plan_dir, cfg["base_plan"]))
    base_pos = node_positions(base)
    os.makedirs(args.out, exist_ok=True)
    variants = globals()[cfg["variants"]] if cfg.get("variants") else VARIANTS
    plan_nodes = {}     # name -> {node id: position}, for neighbour_errors
    for n, (key, var) in enumerate(variants.items()):
        if var is None:     # a removed variant: keeps the numbers (and seeds) of the ones after it
            continue
        p = Plan(cfg, terrain, base_pos, args.seed * 100 + n).generate(var)
        p.fit_weapon_bodies()
        errors = p.validate()
        name = "fort-t1f1-%s-%d.lua" % (args.map, args.start_number + n)
        p.write(os.path.join(args.out, name), var["title"])
        rule_errors, rule_warnings = rules.check_plan(parse_lines(p.actions), aim=cfg.get("aim"))
        rule_warnings += rules.tech_hidden(parse_lines(p.actions), start_fort(cfg.get("spr_map", args.map),
                                                                         {**base_pos, **node_positions(parse_lines(p.actions))}))
        devs = {}
        for line in p.actions:
            if "CREATE_DEVICE" in line:
                d = line.split('DeviceSaveName = "')[1].split('"')[0]
                devs[d] = devs.get(d, 0) + 1
        print("%s [%s] %d actions, devices: %s" % (name, key, len(p.actions), ", ".join("%s:%d" % kv for kv in sorted(devs.items()))))
        chains = rules.node_chains(parse_lines(p.actions), terrain)
        if chains:
            print("   node chains: max %d, avg %.1f (node creations since an anchor)" % (max(chains.values()), sum(chains.values()) / len(chains)))
        for e in errors:
            print("   ERROR:", e)
        for e in rule_errors:
            print("   RULE ERROR:", e)
        for w in rule_warnings:
            print("   RULE WARN:", w)
        for pr in p.problems:
            print("   Note:", pr)
        # each module checked inside the plan, right after its Requires (build order, nodes, the fort-building rules)
        for m in p.modules:
            plan_actions = p.actions
            p.actions = p.with_module(m)
            m_errors = p.validate()
            p.actions = plan_actions
            m_rule_errors, m_rule_warnings = rules.check_plan(parse_lines(p.with_module(m)))
            m_rule_errors = [e for e in m_rule_errors if e not in rule_errors]          # the plan's own are listed above
            m_rule_warnings = [w for w in m_rule_warnings if w not in rule_warnings]
            devs = [ln.split('DeviceSaveName = "')[1].split('"')[0] for ln in m["lines"] if "CREATE_DEVICE" in ln]
            trig = ["%s x%d" % ("/".join(m["types"]), m["count"])] if m["types"] else []
            trig += ["time %d s" % m["time"]] if m.get("time") is not None else []
            trig += ["zone %s damage %d" % (m["zone"], m.get("damage") or 300)] if m.get("zone") else []
            trig += ["posture %s" % "/".join(m["postures"])] if m.get("postures") else []
            trig += ["branch %s" % m["branch"]] if m.get("branch") else []
            trig += ["storage short"] if m.get("storage") else []
            trig += ["%d heavy weapons" % m["heavy"]] if m.get("heavy") else []
            trig += ["with %s built" % m["built"]] if m.get("built") else []
            trig += ["from %d energy" % m["energy_above"]] if m.get("energy_above") else []
            trig += ["if %s drawn" % m["drawn"]] if m.get("drawn") else []
            trig += ["while no plant stands"] if m.get("no_tech") else []
            trig += ["after the heavy weapons"] if m.get("heavy_done") else []
            trig += ["%d heavy weapons built" % m["heavy_built"]] if m.get("heavy_built") else []
            trig += ["%d metal over" % m["reserve"]] if m.get("reserve") else []
            trig += ["(affordable)"] if m.get("afford") else []
            trig += ["surplus %d m / %d e for %d s" % (m["surplus"]["metal"], m["surplus"]["energy"],
                                                       m["surplus"].get("seconds", 20))] if m.get("surplus") else []
            print("   module %s: %d actions (%s), trigger %s%s, requires plan action %d"
                  % (m["name"], len(m["lines"]), ", ".join(devs), " or ".join(trig),
                     " (once %s is in)" % m["after"] if m.get("after") else "", m["requires"]))
            for e in m_errors:
                print("      ERROR:", e)
            for e in m_rule_errors:
                print("      RULE ERROR:", e)
            for w in m_rule_warnings:
                print("      RULE WARN:", w)
        plan_nodes[name] = node_positions(parse_lines(p.actions))
    for e in neighbour_errors(cfg.get("neighbour"), plan_nodes):
        print("ERROR:", e)


def start_fort(map_name, base_pos):
    """The map's starting fort for rules.tech_hidden: (node positions, links) in plan ids (physics.load_startfort);
    None without a readable .spr."""
    import physics
    f = physics.load_startfort(map_name, None, {n: p for n, p in base_pos.items() if n < 10000})
    return None if f is None else ({n: tuple(q) for n, q in f.pos.items()}, set(f.links))


def neighbour_errors(nb, plan_nodes):
    """neighbour {shift, clear}: every plan's nodes against every plan's nodes on the next spot up (the same plan too),
    moved by shift into the lower fort's frame; a pair of starting-fort nodes (ids below 10000) is the map's own."""
    if not nb:
        return []
    (sx, sy), clear = nb["shift"], nb["clear"]
    errors = []
    for low, lpos in plan_nodes.items():
        for up, upos in plan_nodes.items():
            worst = None
            for a, pa in lpos.items():
                for b, pb in upos.items():
                    if a < 10000 and b < 10000:
                        continue
                    d = math.dist(pa, (pb[0] + sx, pb[1] + sy))
                    if d < clear and (worst is None or d < worst[0]):
                        worst = (d, a, pa, b, pb)
            if worst:
                d, a, pa, b, pb = worst
                errors.append("%s below %s: node %d (%d,%d) only %.0f from the upper fort's node %d (%d,%d) (clear %d)"
                              % (low, up, a, pa[0], pa[1], d, b, pb[0], pb[1], clear))
    return errors


if __name__ == "__main__":
    main()
