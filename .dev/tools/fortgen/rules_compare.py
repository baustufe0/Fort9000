"""FORT 9000 - compares the building rules in Lua (ai/rules.lua) with rules.py (.dev/docs/dynamic-fort.md, phase 1).

Both check the same cases: every plan, every plan with each of its modules, damaged copies of every plan (struts, devices
and materials changed at random, always the same ones) and a few small forts built to break one rule each. Every finding
and the numbers behind it (aim, blockers, wind, node chains) must be equal, and every rule must fire at least once.

  py rules_compare.py --lua C:/Tools/Lua/lua5.1.exe [--damaged 6] [--jobs 6] [-v]
"""
import argparse
import copy
import glob
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import rules                                                        # noqa: E402
from fortplan import node_positions, parse_modules, parse_plan      # noqa: E402

RULES = {"short", "fire", "arc", "no_door", "late_door", "aim", "metal_in_body", "box", "no_wind", "half_wind", "one_strut",
         "overlap", "turbine_spacing", "row", "sandbags", "lobbed_spacing", "mine_site", "tech_hidden"}
MATS = ["bracing", "backbracing", "armour", "door", "shield"]
KEYS = ("OriginalNodeAId", "OriginalNodeBId", "PosA", "PosB", "NewNodePos", "GroundPosition", "MaterialSaveName",
        "DeviceSaveName", "LinkT")


# --- cases -----------------------------------------------------------------------------------------------------

def damage(actions, seed):
    """A copy of the plan with 25 random changes."""
    rnd = random.Random(seed)
    acts = copy.deepcopy(actions)
    names = sorted(rules.SIZE)
    for _ in range(25):
        k = rnd.randrange(len(acts))
        a, what = acts[k], rnd.randrange(5)
        if what == 0 and "MaterialSaveName" in a:
            a["MaterialSaveName"] = rnd.choice(MATS)
        elif what == 1 and "LinkT" in a:
            a["LinkT"] = rnd.choice([0.05, 0.2, 0.35, 0.5, 0.65, 0.95])
        elif what == 2 and "LinkT" in a and a["Type"] == "CREATE_DEVICE":
            a["DeviceSaveName"] = rnd.choice(names)
        elif what == 3 and a["Type"] == "CREATE_NODE":
            x, y = a["NewNodePos"]
            a["NewNodePos"] = (x + rnd.randrange(-60, 61), y + rnd.randrange(-60, 61))
        elif what == 4:
            acts.insert(rnd.randrange(len(acts)), acts.pop(k))
    return acts


def small_forts():
    """name -> actions: one floor of 200-wide struts at y 0 (nodes 1.. at x 0, 200, ...), and what breaks a rule."""
    def link(a, pa, b, pb, mat):
        return {"Type": "CREATE_LINK", "OriginalNodeAId": a, "PosA": pa, "OriginalNodeBId": b, "PosB": pb, "MaterialSaveName": mat}

    def dev(name, i, t=0.5):
        return {"Type": "CREATE_DEVICE", "OriginalNodeAId": i, "OriginalNodeBId": i + 1, "LinkT": t, "DeviceSaveName": name}
    floor = [link(i + 1, (200.0 * i, 0.0), i + 2, (200.0 * i + 200, 0.0), "bracing") for i in range(4)]

    def wall(i, x, mat, y0=0.0, y1=-150.0):
        return link(100 + i, (x, y0), 200 + i, (x, y1), mat)
    forts = {
        "late_door": floor + [dev("sniper", 1)] + [wall(i, 700.0 + 5 * i, "backbracing") for i in range(12)] + [wall(50, 330.0, "door")],
        "arc": floor + [dev("mortar", 1), wall(1, 220.0, "armour", -100.0, -400.0)],
        "turbines": floor + [dev("turbine", 1, 0.9), dev("turbine", 2, 0.1), wall(1, 120.0, "armour"), wall(2, 330.0, "armour")],
        "lobbed": floor + [dev("mortar", 1, 0.8), dev("mortar2", 2, 0.2)],
        "sandbags": floor + [dev("sniper", 1), dev("sandbags", 3), dev("mortar", 2), dev("rocketemp", 4)],
        "mine": floor + [{"Type": "CREATE_DEVICE", "GroundPosition": (100.0, 2.0), "DeviceSaveName": "mine"}],
        "sold": floor + [dev("sandbags", 1), dict(dev("sandbags", 1), Type="DESTROY_DEVICE"), dev("laser", 1), dev("laser", 1, 0.7)],
        "upgrade": floor + [dev("rocketemp", 1), wall(1, 220.0, "bracing"), dev("rocket", 1), wall(2, 260.0, "door")],
        "buzzsaw": floor + [wall(1, 330.0, "bracing"), dev("buzzsaw", 1), wall(2, 400.0, "backbracing"), wall(3, 420.0, "door")],
        "short": floor + [link(1, (0.0, 0.0), 9, (20.0, -20.0), "bracing"), link(1, (0.0, 0.0), 10, (0.0, -48.0), "door")],
    }
    # right on the limits: a door 10 and 11 actions after its weapon; a strut 12 and 13 over the barrel (the recession box
    # reaches 12.5), 13 also below it
    for gap in (10, 11):
        forts["door_%d" % gap] = floor + [dev("sniper", 1)] + [wall(i, 700.0 + 5 * i, "backbracing") for i in range(gap - 1)] + [wall(50, 330.0, "door")]
    for y in (-62.0, -63.0, -37.0):
        forts["box_edge%d" % y] = floor + [link(300, (330.0, y), 301, (390.0, y), "bracing"), dev("sniper", 1)]
    return forts


def slabs():
    """name -> (actions, terrain): a turbine beside a slab of rock 6 and 20 thick (a ray may graze rock up to 4 deep)."""
    from terrain import Terrain
    floor = small_forts()["sold"][:4]
    turbine = {"Type": "CREATE_DEVICE", "OriginalNodeAId": 1, "OriginalNodeBId": 2, "LinkT": 0.5, "DeviceSaveName": "turbine"}
    return {"slab_%d" % h: (floor + [turbine], Terrain([[(200.0, -34.0 - h / 2), (900.0, -34.0 - h / 2), (900.0, -34.0 + h / 2), (200.0, -34.0 + h / 2)]]))
            for h in (6, 20, 200)}


def plan_cases(path, damaged):
    """[(name, actions, dir, aim, map folder or terrain, full)] of one plan file (None: the small forts)."""
    if path is None:
        return [("small:%s:%d" % (n, d), a, d, (18, 18), t, True) for n, (a, t) in
                sorted(list(slabs().items()) + [(n, (a, None)) for n, a in small_forts().items()]) for d in (1, -1)]
    head, acts = parse_plan(path)
    folder = os.path.basename(os.path.dirname(path))
    d, aim, base = -1 if head.get("team") == 2 else 1, rules.AIM_BY_FOLDER.get(folder), os.path.basename(path)[:-4]
    out = [(base, acts, d, aim or (10, 10), folder, True)]
    for m in parse_modules(path):
        k = m["requires"]
        out.append((base + ":" + m["name"], acts[:k] + m["actions"] + acts[k:], d, aim, None, False))
    for i in range(damaged):
        out.append(("%s:damaged%d" % (base, i), damage(acts, base + str(i)), d, aim or (10, 10), folder if i == 0 else None, i == 0))
    return out


def surroundings(folder, actions):
    """(terrain, starting fort) of the plan's map; None where the generator does not know them."""
    if folder is None:
        return None, None
    if not isinstance(folder, str):
        return folder, None             # a small fort's own rock
    import gen_fort
    import physics
    if folder not in gen_fort.MAPS:
        return None, None
    m = gen_fort.MAPS[folder].get("spr_map", folder)
    try:
        return physics.load_terrain(folder), gen_fort.start_fort(m, node_positions(actions))
    except (OSError, KeyError):
        return None, None


# --- the two sides ---------------------------------------------------------------------------------------------

def lua_value(v):
    if isinstance(v, tuple):
        return "P(%r,%r)" % v
    return '"%s"' % v if isinstance(v, str) else repr(v)


def write_case(fh, name, acts, d, aim, terrain, start, full):
    fh.write('(function() Case("%s", { dir = %d, full = %s,\n' % (name, d, "true" if full else "false"))
    if aim:
        fh.write("aim = { %d, %d },\n" % aim)
    if terrain:
        fh.write("terrain = { polys = {\n%s } },\n" % ",\n".join("{ %s }" % ", ".join(lua_value(tuple(p)) for p in poly) for poly in terrain.polys))
    if start:
        fh.write("start = { pos = { %s },\nlinks = { %s } },\n" % (
            ", ".join("[%d] = %s" % (n, lua_value(tuple(p))) for n, p in sorted(start[0].items())),
            ", ".join("{ %d, %d }" % tuple(sorted(pr)) for pr in sorted(start[1], key=sorted) if len(pr) == 2)))
    fh.write("actions = {\n")
    for a in acts:
        fh.write("{ Type = %s, %s },\n" % (a["Type"], ", ".join("%s = %s" % (k, lua_value(a[k])) for k in KEYS if k in a)))
    fh.write("} }) end)();\n")


def python_lines(name, acts, d, aim, terrain, start, full):
    out = []
    errors, warnings = rules.check_plan(acts, d, terrain, aim)
    out += [name + "|E|" + e for e in errors] + [name + "|W|" + w for w in warnings]
    out += [name + "|T|" + t for t in rules.tech_hidden(acts, start)]
    pos, links, devices, _ = rules.build_state(acts)
    for i, (n, ia, ib, t, pair, k) in enumerate(devices, 1):
        if ia not in pos or ib not in pos:
            continue
        p = rules._point(pos, ia, ib, t)
        if n in rules.WEAPONS:
            v = []
            for cautious in (False, True):
                v += ["%.3f" % b[5] for b in rules.fire_blockers(links, pos, n, p, k, d, cautious)] + ["/"]
            out.append("%s|V|%d blockers %s" % (name, i, " ".join(v)))
        if n in rules.DIRECT and full:
            gap = rules.door_gap(links, pos, n, p, k, d)
            out.append("%s|V|%d aim %d %d door %s" % ((name, i) + rules.aim_window(links, pos, n, p, k, d) + ("nil" if gap is None else gap,)))
        if n in rules.TURBINES:
            out.append("%s|V|%d wind %.4f %.4f" % ((name, i) + rules.wind_rays(links, pos, rules.turbine_hub(p), terrain)))
    if full:
        out.append("%s|V|chains %s" % (name, " ".join("%d:%d" % kv for kv in sorted(rules.node_chains(acts, terrain).items()))))
    return out


def compare(job):
    """(cases, findings, rules fired, differences) of one plan."""
    path, damaged, lua, luafile = job
    cases = plan_cases(path, damaged)
    want = []
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, "cases.lua")
        with open(f, "w") as fh:
            for name, acts, d, aim, folder, full in cases:
                terrain, start = surroundings(folder, acts)
                write_case(fh, name, acts, d, aim, terrain, start, full)
                want += python_lines(name, acts, d, aim, terrain, start, full)
        r = subprocess.run([lua, os.path.join(HERE, "rules_compare.lua"), luafile, f], capture_output=True, text=True)
    if r.returncode:
        return len(cases), 0, set(), ["%s: Lua failed: %s" % (path, r.stderr.strip())]
    got, fired = [], set()
    for line in r.stdout.splitlines():
        name, kind, text = line.split("|", 2)
        if ":" in kind:
            kind, rule = kind.split(":")
            fired.add(rule)
        got.append("%s|%s|%s" % (name, kind, text))
    diff = []
    if want != got:
        a, b = set(want), set(got)
        diff = ["only Python: " + x for x in want if x not in b] + ["only Lua:    " + x for x in got if x not in a]
        diff = diff or ["%s: same findings, another order or number" % path]
    return len(cases), sum("|V|" not in x for x in want), fired, diff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lua", default="lua5.1")
    ap.add_argument("--rules", default=os.path.join(MOD, "ai", "rules.lua"), help="the Lua rules to test")
    ap.add_argument("--damaged", type=int, default=6, help="damaged copies per plan")
    ap.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    ap.add_argument("-v", action="store_true", help="show every difference, not the first 20")
    args = ap.parse_args()
    plans = sorted(glob.glob(os.path.join(MOD, "fortplans", "*", "*.lua")))
    jobs = [(p, args.damaged, args.lua, args.rules) for p in plans + [None]]
    with ProcessPoolExecutor(args.jobs) as ex:
        res = list(ex.map(compare, jobs))
    diff = [d for r in res for d in r[3]]
    silent = RULES - set().union(*(r[2] for r in res))
    for d in diff if args.v else diff[:20]:
        print(d)
    print("rules compared: %d plans, %d cases, %d findings, %d differences, rules never fired: %s"
          % (len(plans), sum(r[0] for r in res), sum(r[1] for r in res), len(diff), " ".join(sorted(silent)) or "none"))
    return 1 if diff or silent else 0


if __name__ == "__main__":
    sys.exit(main())
