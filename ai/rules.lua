-- FORT 9000 - the building rules in Lua: a port of .dev/tools/fortgen/rules.py, function by function under the same names
-- (.dev/docs/dynamic-fort.md, phase 1). The reasons behind the numbers are in rules.py and .dev/docs/building-rules.md.
-- Change both files together: .dev/tools/fortgen/rules_compare.py runs both on every plan and on broken ones (run_tests.sh).
--
-- Not loaded by ai.lua yet. No game function is called here, so it runs in plain Lua 5.1 as well. Deterministic: pairs()
-- only where the order cannot change the result; findings come in the order of the actions.
--
-- Positions are tables with x and y (y grows downward). A state (build_state) holds
--   pos     node id -> position
--   links   list of { mat, a, b, k, key } in the order the struts were first built (k: action index, from 1)
--   byKey   key(a, b) -> the same entries
--   devices list of { name, a, b, t, key, k }
--   ground  list of { name, pos }
-- A finding is { rule = <short name>, text = <the message rules.py prints> }.

CAI_Rules = {}
local R = CAI_Rules

local function set(...)
	local s = {}
	for _, v in ipairs({ ... }) do s[v] = true end
	return s
end

R.SIZE = {
	machinegun = { 40, 40 }, minigun = { 40, 40 }, sniper = { 70, 45 }, sniper2 = { 70, 45 },
	mortar = { 40, 30 }, mortar2 = { 40, 30 }, cannon = { 95, 60 }, cannon20mm = { 90, 55 }, laser = { 50, 50 },
	flak = { 40, 59 }, shotgun = { 40, 59 }, rocket = { 40, 56 }, rocketemp = { 40, 56 }, firebeam = { 50, 50 },
	battery = { 40, 40 }, store = { 40, 40 }, turbine = { 40, 63 }, turbine2 = { 40, 63 }, sandbags = { 40, 25 },
	workshop = { 90, 45 }, factory = { 90, 45 }, upgrade = { 90, 45 }, munitions = { 45, 85 }, armoury = { 45, 85 },
	smokebomb = { 40, 40 }, buzzsaw = { 40, 40 },
	missile = { 63.75, 90 }, missile2 = { 63.75, 90 }, missileinv = { 63.75, 90 }, missile2inv = { 63.75, 90 },
}
R.BOX_TOP = { machinegun = 81, minigun = 81, sniper = 91, sniper2 = 91, mortar = 61, mortar2 = 61,
	cannon = 121, cannon20mm = 111, laser = 101, firebeam = 101, flak = 118, shotgun = 118,
	rocket = 112, rocketemp = 112, turbine = 127, turbine2 = 127, battery = 81, store = 81,
	workshop = 91, factory = 91, upgrade = 91, munitions = 170, armoury = 170, sandbags = 51,
	smokebomb = 127, buzzsaw = 81 }
R.TALL = set("rocket", "rocketemp", "flak", "shotgun", "smokebomb")
R.DIRECT = set("machinegun", "minigun", "sniper", "sniper2", "cannon", "cannon20mm", "laser", "flak", "shotgun",
	"rocket", "rocketemp", "firebeam", "buzzsaw")
R.BG_BLOCKED = set("buzzsaw")
R.BG_BARREL = { buzzsaw = 60 }
R.LOBBED = set("mortar", "mortar2", "smokebomb")
R.MORTARS = set("mortar", "mortar2")
R.WEAPONS = set("machinegun", "minigun", "sniper", "sniper2", "cannon", "cannon20mm", "laser", "flak", "shotgun",
	"rocket", "rocketemp", "firebeam", "buzzsaw", "mortar", "mortar2", "smokebomb")
R.ANTI_AIR_ONLY = set("machinegun", "minigun")
R.ROW_TOL = 50
R.TURBINES = set("turbine", "turbine2")
R.UPGRADE_OF = { minigun = "machinegun", sniper2 = "sniper", mortar2 = "mortar", mine2 = "mine", turbine2 = "turbine",
	shotgun = "flak", rocket = "rocketemp" }
R.FOREGROUND = set("bracing", "armour", "door")
R.FOREGROUND_BG = set("bracing", "armour", "door", "backbracing")
R.METAL = set("armour", "door", "shield", "portal")
R.MIN_LENGTH = 37.5
R.MIN_DOOR_LENGTH = 49
R.FIRE_RANGE = 600
R.RECESSION = { machinegun = { 42.5, 62.5 }, minigun = { 130, 330 }, sniper = { 200, 400 }, sniper2 = { 200, 400 },
	cannon = { 200, 400 }, cannon20mm = { 200, 400 }, laser = { 130, 330 }, firebeam = { 130, 330 },
	flak = { 60, 140 }, shotgun = { 70, 170 }, rocket = { 70, 170 }, rocketemp = { 70, 170 }, buzzsaw = { 130, 330 } }
R.RECESSION_Y = { machinegun = 40, minigun = 40, sniper = 50, sniper2 = 50, cannon = 70, cannon20mm = 60, laser = 60,
	firebeam = 60, flak = 60, shotgun = 65, rocket = 65, rocketemp = 65, buzzsaw = 65 }
R.RECESSION_H = 12.5
R.BODY_SHIFT = { sniper = 40, sniper2 = 40, cannon = 18, cannon20mm = 18 }
R.BODY_MARGIN = 5
R.BODY_STRUT_PAD = 10
R.METAL_CLEARANCE = 10
R.OLD_RECESSION = 200
R.OLD_RECESSION_MG = 20
R.DOOR_GAP_MAX = 10
R.DEVICE_CLEARANCE = 7
R.MORTAR_ARC = { 300, 520 }
R.TURBINE_SPACING = 90
R.MORTAR_SPACING = 90
R.WIND_MIN, R.WIND_MAX, R.WIND_ANGLE, R.WIND_STEP = 25, 600, 10, 2
R.WIND_OPEN = 0.5
R.TECH = set("workshop", "factory", "upgrade", "munitions", "armoury")

local DEFAULT_SIZE = { 40, 40 }
local NO_BOX = { 0, 0 }
local abs, floor, max, min, sqrt = math.abs, math.floor, math.max, math.min, math.sqrt

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return sqrt(dx * dx + dy * dy)
end

-- the strut's name: the same for a-b and b-a
function R.key(a, b)
	if a > b then a, b = b, a end
	return a .. "-" .. b
end

-- to the nearest whole number, halves to the even one (Python's round)
local function round(v)
	local f = floor(v)
	local d = v - f
	if d > 0.5 or (d == 0.5 and f % 2 == 1) then f = f + 1 end
	return f
end

local function fmt(p)
	return string.format("(%d,%d)", round(p.x), round(p.y))
end

-- a < b byte by byte: the < of strings follows the computer's language settings
local function bytesLess(a, b)
	for i = 1, min(#a, #b) do
		local x, y = string.byte(a, i), string.byte(b, i)
		if x ~= y then return x < y end
	end
	return #a < #b
end

function R.body_overlaps(name, p, a, b, dir, margin)
	local w = (R.SIZE[name] or DEFAULT_SIZE)[1] - (margin or R.BODY_MARGIN)
	local cx = p.x + dir * (R.BODY_SHIFT[name] or 0)
	local top = p.y - (R.BOX_TOP[name] or 81)
	local n = max(2, floor(dist(a, b) / 2))
	for k = 0, n do
		local x, y = a.x + (b.x - a.x) * k / n, a.y + (b.y - a.y) * k / n
		if abs(x - cx) < w and top < y and y < p.y - R.BODY_MARGIN then return true end
	end
	return false
end

function R.recessed(name, d, p, a, b, dir)
	local box = R.RECESSION[name] or NO_BOX
	return (box[1] <= d and d <= box[2]) or R.body_overlaps(name, p, a, b, dir)
end

function R.in_recession_box(name, p, a, b, dir)
	local box = R.RECESSION[name] or NO_BOX
	local cy = p.y - (R.RECESSION_Y[name] or 0)
	local n = max(2, floor(dist(a, b) / 2))
	for k = 0, n do
		local x, y = a.x + (b.x - a.x) * k / n, a.y + (b.y - a.y) * k / n
		local ahead = dir * (x - p.x)
		if box[1] <= ahead and ahead <= box[2] and abs(y - cy) <= R.RECESSION_H then return true end
	end
	return false
end

local function cross(o, a, b)
	return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
end

function R.segments_cross(p1, p2, q1, q2)
	local d1, d2 = cross(q1, q2, p1), cross(q1, q2, p2)
	if not ((d1 > 1e-6 and d2 < -1e-6) or (d1 < -1e-6 and d2 > 1e-6)) then return false end
	local d3, d4 = cross(p1, p2, q1), cross(p1, p2, q2)
	return (d3 > 1e-6 and d4 < -1e-6) or (d3 < -1e-6 and d4 > 1e-6)
end

function R.build_state(actions)
	local st = { pos = {}, links = {}, byKey = {}, devices = {}, ground = {} }
	local pos = st.pos
	local function link(a, k)
		local key = R.key(a.OriginalNodeAId, a.OriginalNodeBId)
		local l = st.byKey[key]
		if l == nil then
			l = { key = key }
			st.byKey[key] = l
			st.links[#st.links + 1] = l
		end
		l.mat, l.a, l.b, l.k = a.MaterialSaveName, a.OriginalNodeAId, a.OriginalNodeBId, k
	end
	for k, a in ipairs(actions) do
		local ida, idb = a.OriginalNodeAId, a.OriginalNodeBId
		if ida and a.PosA and pos[ida] == nil then pos[ida] = a.PosA end
		if a.Type == CREATE_NODE then
			pos[idb] = a.NewNodePos
			link(a, k)
		elseif idb and a.PosB and pos[idb] == nil then
			pos[idb] = a.PosB
		end
		if a.Type == CREATE_LINK then
			link(a, k)
		elseif a.Type == CREATE_DEVICE then
			local name = a.DeviceSaveName
			if a.GroundPosition then
				st.ground[#st.ground + 1] = { name = name, pos = a.GroundPosition }
			else
				local key, first = R.key(ida, idb), nil
				-- an upgrade replaces the device at its place and keeps the action of the first placement
				local base = R.UPGRADE_OF[name]
				if base then
					local keep = {}
					for _, d in ipairs(st.devices) do
						if d.name == base and d.key == key and abs(d.t - a.LinkT) < 0.02 then
							first = first or d.k
						else
							keep[#keep + 1] = d
						end
					end
					st.devices = keep
				end
				st.devices[#st.devices + 1] = { name = name, a = ida, b = idb, t = a.LinkT, key = key, k = first or k }
			end
		elseif a.Type == DESTROY_DEVICE and ida and idb then
			local key, keep = R.key(ida, idb), {}
			for _, d in ipairs(st.devices) do
				if not (d.name == a.DeviceSaveName and d.key == key) then keep[#keep + 1] = d end
			end
			st.devices = keep
		end
	end
	return st
end

-- terrain: { polys = { { {x=,y=}, ... }, ... } } (terrain.py)
local function pointInPoly(p, poly)
	local inside, n = false, #poly
	for i = 1, n do
		local a, b = poly[i], poly[i % n + 1]
		if (a.y > p.y) ~= (b.y > p.y) and a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y) > p.x then inside = not inside end
	end
	return inside
end

function R.terrain_inside(terrain, p)
	for _, poly in ipairs(terrain.polys) do
		if pointInPoly(p, poly) then return true end
	end
	return false
end

-- distance to the nearest edge of the rock
function R.terrain_distance(terrain, p)
	local best = 1e18
	for _, poly in ipairs(terrain.polys) do
		local n = #poly
		for i = 1, n do
			local a, b = poly[i], poly[i % n + 1]
			local dx, dy = b.x - a.x, b.y - a.y
			local l2 = dx * dx + dy * dy
			local t = l2 == 0 and 0 or max(0, min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / l2))
			best = min(best, dist(p, { x = a.x + t * dx, y = a.y + t * dy }))
		end
	end
	return best
end

function R.terrain_segment_clear(terrain, a, b, endMargin)
	endMargin = endMargin or 12
	local len = dist(a, b)
	local n = max(2, floor(len / 8))
	for i = 1, n - 1 do
		local t = i / n
		if t * len >= endMargin and (1 - t) * len >= endMargin then
			local q = { x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t }
			if R.terrain_inside(terrain, q) and R.terrain_distance(terrain, q) > 4 then return false end
		end
	end
	return true
end

function R.node_chains(actions, terrain, groundTol)
	local depth = {}
	for _, a in ipairs(actions) do
		if a.Type == CREATE_NODE then
			local p = a.NewNodePos
			local onGround = terrain and (R.terrain_inside(terrain, p) or R.terrain_distance(terrain, p) <= (groundTol or 3))
			depth[a.OriginalNodeBId] = onGround and 0 or (depth[a.OriginalNodeAId] or 0) + 1
		end
	end
	return depth
end

function R.point(pos, ida, idb, t)
	local a, b = pos[ida], pos[idb]
	return { x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t }
end

-- the struts of the materials mats crossing p-q, but for the one with the key skip
function R.blocking(st, p, q, skip, mats)
	mats = mats or R.FOREGROUND
	local pos, out = st.pos, {}
	for _, l in ipairs(st.links) do
		if mats[l.mat] and l.key ~= skip then
			local a, b = pos[l.a], pos[l.b]
			if a and b and R.segments_cross(p, q, a, b) then out[#out + 1] = l end
		end
	end
	return out
end

local function crossDist(p, q, a, b)
	local dx, dy, ex, ey = q.x - p.x, q.y - p.y, b.x - a.x, b.y - a.y
	local den = dx * ey - dy * ex
	if abs(den) < 1e-9 then return 0 end
	return ((a.x - p.x) * ey - (a.y - p.y) * ex) / den * sqrt(dx * dx + dy * dy)
end

function R.wind_rays(st, hub, terrain)
	local out = {}
	for side = -1, 1, 2 do
		local n, clear = 0, 0
		for deg = -R.WIND_ANGLE, R.WIND_ANGLE, R.WIND_STEP do
			local r = math.rad(deg)
			local dx, dy = side * math.cos(r), math.sin(r)
			local p = { x = hub.x + R.WIND_MIN * dx, y = hub.y + R.WIND_MIN * dy }
			local q = { x = hub.x + R.WIND_MAX * dx, y = hub.y + R.WIND_MAX * dy }
			n = n + 1
			if #R.blocking(st, p, q) == 0 and (not terrain or R.terrain_segment_clear(terrain, p, q, 0)) then clear = clear + 1 end
		end
		out[#out + 1] = clear / n
	end
	return out[1], out[2]
end

function R.turbine_hub(p)
	return { x = p.x, y = p.y - 0.55 * R.SIZE.turbine[2] }
end

function R.fire_lines(name, p, dir)
	local h = (R.SIZE[name] or DEFAULT_SIZE)[2]
	if R.BG_BLOCKED[name] then
		local x0, x1 = p.x + dir * R.BG_BARREL[name], p.x + dir * R.FIRE_RANGE
		local y0, y1 = p.y - 0.6 * h, p.y - R.RECESSION_Y[name]
		return { { { x = x0, y = y0 }, { x = x1, y = y0 } }, { { x = x0, y = y1 }, { x = x1, y = y1 } } }
	end
	if R.DIRECT[name] then
		local y = p.y - (R.RECESSION_Y[name] or 0.6 * h)
		return { { { x = p.x, y = y }, { x = p.x + dir * R.FIRE_RANGE, y = y } } }
	end
	if R.LOBBED[name] then
		local y = p.y - 0.6 * h
		return { { { x = p.x, y = y }, { x = p.x + dir * R.MORTAR_ARC[1], y = y - R.MORTAR_ARC[2] } } }
	end
	return {}
end

function R.blocking_mats(name)
	return R.BG_BLOCKED[name] and R.FOREGROUND_BG or R.FOREGROUND
end

local function bgBlock(name, m, k, kDev)
	return R.BG_BLOCKED[name] and (m == "backbracing" or (m == "bracing" and k < kDev))
end

-- list of { link = <strut>, dist = <ahead> }
function R.fire_blockers(st, name, p, kDev, dir, cautious)
	local pos, out = st.pos, {}
	for _, line in ipairs(R.fire_lines(name, p, dir)) do
		for _, l in ipairs(R.blocking(st, line[1], line[2], nil, R.blocking_mats(name))) do
			if l.mat ~= "door" then
				local a, b = pos[l.a], pos[l.b]
				local d = crossDist(line[1], line[2], a, b)
				local free = false
				if not bgBlock(name, l.mat, l.k, kDev) and l.k < kDev then
					if not R.DIRECT[name] then
						free = d <= R.OLD_RECESSION
					else
						free = R.recessed(name, d, p, a, b, dir)
							and not (cautious and d > (name == "machinegun" and R.OLD_RECESSION_MG or R.OLD_RECESSION))
					end
				end
				if not free then out[#out + 1] = { link = l, dist = d } end
			end
		end
	end
	return out
end

-- degrees down, degrees up
function R.aim_window(st, name, p, kDev, dir, limit)
	local pos, mats = st.pos, R.blocking_mats(name)
	local muzzle = { x = p.x + dir * (R.BG_BARREL[name] or 0),
		y = p.y - (R.RECESSION_Y[name] or 0.6 * (R.SIZE[name] or DEFAULT_SIZE)[2]) }
	local function stopped(q)
		for _, l in ipairs(R.blocking(st, muzzle, q, nil, mats)) do
			if l.mat ~= "door" then
				if bgBlock(name, l.mat, l.k, kDev) then return true end
				local a, b = pos[l.a], pos[l.b]
				if not (l.k < kDev and (R.in_recession_box(name, p, a, b, dir) or R.body_overlaps(name, p, a, b, dir))) then
					return true
				end
			end
		end
		return false
	end
	local out = {}
	for sign = 1, -1, -2 do
		local free = 0
		for deg = 1, limit or 45 do
			local r = math.rad(deg)
			if stopped({ x = muzzle.x + dir * R.FIRE_RANGE * math.cos(r), y = muzzle.y + sign * R.FIRE_RANGE * math.sin(r) }) then break end
			free = deg
		end
		out[#out + 1] = free
	end
	return out[1], out[2]
end

-- actions between a direct weapon and its first door (negative: the door stands first), nil without one
function R.door_gap(st, name, p, kDev, dir)
	local pos, first = st.pos, nil
	for _, line in ipairs(R.fire_lines(name, p, dir)) do
		for _, l in ipairs(st.links) do
			if l.mat == "door" and pos[l.a] and pos[l.b] and (first == nil or l.k < first)
				and R.segments_cross(line[1], line[2], pos[l.a], pos[l.b]) then first = l.k end
		end
	end
	return first and first - kDev
end

local function inTriangle(x, y, a, b, c)
	local d = (b.y - c.y) * (a.x - c.x) + (c.x - b.x) * (a.y - c.y)
	if abs(d) < 1e-9 then return false end
	local l1 = ((b.y - c.y) * (x - c.x) + (c.x - b.x) * (y - c.y)) / d
	local l2 = ((c.y - a.y) * (x - c.x) + (a.x - c.x) * (y - c.y)) / d
	return l1 >= -1e-6 and l2 >= -1e-6 and 1 - l1 - l2 >= -1e-6
end

-- start: { pos = id -> position, links = { { a, b }, ... } } of the starting fort. Nothing is checked without it.
function R.tech_hidden(actions, start)
	local out = {}
	if not start then return out end
	local st = R.build_state(actions)
	local all = {}
	for id, p in pairs(start.pos) do all[id] = p end
	for id, p in pairs(st.pos) do all[id] = p end
	for _, d in ipairs(st.devices) do
		if R.TECH[d.name] and all[d.a] and all[d.b] then
			local adj, list, seen = {}, {}, {}
			local function add(a, b)
				local key = R.key(a, b)
				if a == b or seen[key] or not (all[a] and all[b]) then return end
				seen[key] = true
				adj[a], adj[b] = adj[a] or {}, adj[b] or {}
				adj[a][b], adj[b][a] = true, true
				list[#list + 1] = { min(a, b), max(a, b) }
			end
			for _, l in ipairs(start.links) do add(l[1], l[2]) end
			for _, l in ipairs(st.links) do
				if l.k < d.k and l.mat ~= "rope" and l.mat ~= "fuse" then add(l.a, l.b) end
			end
			local tris = {}
			for _, l in ipairs(list) do
				-- the order of the triangles does not matter: a point is hidden by any of them
				for c in pairs(adj[l[2]]) do
					if c > l[2] and adj[l[1]][c] then tris[#tris + 1] = { all[l[1]], all[l[2]], all[c] } end
				end
			end
			local p = R.point(all, d.a, d.b, d.t)
			local w, top = R.SIZE[d.name][1], R.BOX_TOP[d.name]
			local miss, first = 0, nil
			for xi = -4, 4 do
				for yi = 0, 5 do
					local x, y = p.x + (w - 4) * xi / 4, p.y - 4 - (top - 6) * yi / 5
					local hidden = false
					for _, t in ipairs(tris) do
						if inTriangle(x, y, t[1], t[2], t[3]) then hidden = true; break end
					end
					if not hidden then
						miss = miss + 1
						first = first or { x = x, y = y }
					end
				end
			end
			if miss > 0 then
				out[#out + 1] = { rule = "tech_hidden", text = string.format(
					"%s at %s not hidden when placed: %d of 54 points of its box outside closed triangles, e.g. %s",
					d.name, fmt(p), miss, fmt(first)) }
			end
		end
	end
	return out
end

-- the checks on one device alone
local function checkDevice(st, d, opts, err, warn)
	local pos, dir, name = st.pos, opts.dir, d.name
	local p = R.point(pos, d.a, d.b, d.t)
	local w = (R.SIZE[name] or DEFAULT_SIZE)[1]
	local where = name .. " at " .. fmt(p)
	local offence = R.DIRECT[name] and not R.ANTI_AIR_ONLY[name]

	local b = R.fire_blockers(st, name, p, d.k, dir)[1]
	if b then
		err(R.DIRECT[name] and "fire" or "arc", string.format("%s: %s blocked by %s %s-%s, %d ahead%s", where,
			R.DIRECT[name] and "line of fire" or "mortar arc", b.link.mat, fmt(pos[b.link.a]), fmt(pos[b.link.b]), round(b.dist),
			b.link.k > d.k and " (built after the weapon, not recessed)" or " (outside the recession box and the body)"))
	end
	if offence then
		local gap = R.door_gap(st, name, p, d.k, dir)
		if gap == nil then
			warn("no_door", where .. ": no door in its line of fire")
		elseif gap > R.DOOR_GAP_MAX then
			warn("late_door", string.format("%s: its door comes %d actions after it", where, gap))
		end
		if opts.aim then
			local down, up = R.aim_window(st, name, p, d.k, dir)
			if down < opts.aim[1] or up < opts.aim[2] then
				warn("aim", string.format("%s: can aim %d down, %d up (the map asks %d, %d)", where, down, up, opts.aim[1], opts.aim[2]))
			end
		end
	end
	if R.WEAPONS[name] then
		local hit
		for _, l in ipairs(st.links) do
			if R.METAL[l.mat] and l.key ~= d.key and pos[l.a] and pos[l.b] and (hit == nil or l.k < hit.k)
				and R.body_overlaps(name, p, pos[l.a], pos[l.b], dir, -R.METAL_CLEARANCE) then hit = l end
		end
		if hit then
			err("metal_in_body", string.format("%s: %s %s-%s reaches into its body (metal is not recessed, CS_UNSTABLE)",
				where, hit.mat, fmt(pos[hit.a]), fmt(pos[hit.b])))
		end
	end
	local top = R.BOX_TOP[name]
	if top and not R.TURBINES[name] then
		local hit
		for side = -1, 1 do
			local x = p.x + side * w / 2
			for _, l in ipairs(R.blocking(st, { x = x, y = p.y - 3 }, { x = x, y = p.y - top }, d.key)) do
				if l.a ~= d.a and l.a ~= d.b and l.b ~= d.a and l.b ~= d.b then
					local h = { l.mat, fmt(pos[l.a]), fmt(pos[l.b]) }
					for i = 1, 3 do
						if hit == nil or bytesLess(h[i], hit[i]) then hit = h; break end
						if h[i] ~= hit[i] then break end
					end
				end
			end
		end
		if hit then
			(R.TALL[name] and err or warn)("box", string.format("%s: %s %s-%s inside its box (%d high)", where, hit[1], hit[2], hit[3], top))
		end
	end
	if R.TURBINES[name] then
		local left, right = R.wind_rays(st, R.turbine_hub(p), opts.terrain)
		local info = string.format("%d%% / %d%% of the rays clear", floor(100 * left), floor(100 * right))
		if left < R.WIND_OPEN and right < R.WIND_OPEN then
			err("no_wind", string.format("%s: no wind (%s)", where, info))
		elseif left < R.WIND_OPEN or right < R.WIND_OPEN then
			warn("half_wind", string.format("%s: wind blocked on the %s side (%s)", where, left < R.WIND_OPEN and "left" or "right", info))
		end
	end
end

-- the checks on two devices, d1 built (or listed) before d2
local function checkPair(st, d1, d2, dir, err)
	local pos, n1, n2 = st.pos, d1.name, d2.name
	local p1, p2 = R.point(pos, d1.a, d1.b, d1.t), R.point(pos, d2.a, d2.b, d2.t)
	local dy = abs(p1.y - p2.y)
	if d1.key == d2.key then
		err("one_strut", string.format("%s at %s and %s at %s share one strut (one device per strut)", n1, fmt(p1), n2, fmt(p2)))
	elseif dy < 10 then
		local c1 = p1.x + dir * (R.BODY_SHIFT[n1] or 0)
		local c2 = p2.x + dir * (R.BODY_SHIFT[n2] or 0)
		if abs(c1 - c2) < (R.SIZE[n1] or DEFAULT_SIZE)[1] + (R.SIZE[n2] or DEFAULT_SIZE)[1] + R.DEVICE_CLEARANCE then
			err("overlap", string.format("%s at %s and %s at %s overlap (neighbouring struts)", n1, fmt(p1), n2, fmt(p2)))
		end
	end
	if R.TURBINES[n1] and R.TURBINES[n2] and dy < 20 and dist(p1, p2) < R.TURBINE_SPACING then
		err("turbine_spacing", string.format("turbines at %s and %s only %d apart (need %d)", fmt(p1), fmt(p2), round(dist(p1, p2)), R.TURBINE_SPACING))
	end
	if R.WEAPONS[n1] and R.WEAPONS[n2] and dy < R.ROW_TOL then
		local nf, pf, nr, pr = n1, p1, n2, p2
		if dir * (p2.x - p1.x) > 0 then nf, pf, nr, pr = n2, p2, n1, p1 end
		if not (nr == "machinegun" or (R.LOBBED[nr] and R.LOBBED[nf])) then
			err("row", string.format("%s at %s stands in front of %s at %s in one row (weapons block each other's line of fire)",
				nf, fmt(pf), nr, fmt(pr)))
		end
	end
	local function sandbags(w, pw, s, ps)
		if R.WEAPONS[w] and not R.ANTI_AIR_ONLY[w] and not R.MORTARS[w] and s == "sandbags" and dy < R.ROW_TOL
			and dir * (ps.x - pw.x) > 0 then
			err("sandbags", string.format("sandbags at %s stand in front of %s at %s in one row (they block its line of fire)",
				fmt(ps), w, fmt(pw)))
		end
	end
	sandbags(n1, p1, n2, p2)
	sandbags(n2, p2, n1, p1)
	if R.LOBBED[n1] and R.LOBBED[n2] and dy < 20 and dist(p1, p2) < R.MORTAR_SPACING then
		err("lobbed_spacing", string.format("%s at %s and %s at %s only %d apart (need %d)", n1, fmt(p1), n2, fmt(p2),
			round(dist(p1, p2)), R.MORTAR_SPACING))
	end
end

-- All checks on a state. opts: dir (+1: enemy to the right, the default), terrain, aim { down, up }. Returns errors, warnings.
function R.check_state(st, opts)
	opts = opts or {}
	opts = { dir = opts.dir or 1, terrain = opts.terrain, aim = opts.aim }
	local errors, warnings, pos = {}, {}, st.pos
	local function err(rule, text) errors[#errors + 1] = { rule = rule, text = text } end
	local function warn(rule, text) warnings[#warnings + 1] = { rule = rule, text = text } end

	for _, l in ipairs(st.links) do
		local a, b = pos[l.a], pos[l.b]
		if a and b then
			local len, need = dist(a, b), l.mat == "door" and R.MIN_DOOR_LENGTH or R.MIN_LENGTH
			if len < need - 0.5 then
				err("short", string.format("strut %s-%s %s too short (%d < %.1f)", fmt(a), fmt(b), l.mat, round(len), need))
			end
		end
	end
	local standing = {}
	for _, d in ipairs(st.devices) do
		if pos[d.a] and pos[d.b] then
			standing[#standing + 1] = d
			checkDevice(st, d, opts, err, warn)
		end
	end
	for i = 1, #standing do
		for j = i + 1, #standing do checkPair(st, standing[i], standing[j], opts.dir, err) end
	end
	for _, g in ipairs(st.ground) do
		if g.name == "mine" or g.name == "mine2" then
			for _, l in ipairs(st.links) do
				local a, b = pos[l.a], pos[l.b]
				if a and b and abs(a.y - g.pos.y) < 6 and abs(b.y - g.pos.y) < 6
					and min(a.x, b.x) - 40 < g.pos.x and g.pos.x < max(a.x, b.x) + 40 then
					err("mine_site", string.format("%s strut %s-%s lies on the mine site at %s", l.mat, fmt(a), fmt(b), fmt(g.pos)))
				end
			end
		end
	end
	return errors, warnings
end

function R.check_plan(actions, opts)
	return R.check_state(R.build_state(actions), opts)
end
