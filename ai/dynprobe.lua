-- FORT 9000 - engine probe for the dynamic fort (.dev/docs/dynamic-fort.md, phase 0). Testing only: loaded when
-- ai/fortplans.lua has EngineProbe = { Dynamic = true }, which publish.py refuses.
--
-- What it does, one step per second (log lines "[CAI] T<team> DYNP ..."):
--   GROUND  tries new nodes on the rock beside the fort, in front and behind, from the lowest nodes: the game's answer, what
--           it cost, whether it became a foundation; whatever was built is removed again
--   TIME    how long the building rules (ai/rules.lua) take in the game's Lua. GetRealTime is only logged, never used
--           for a decision and never stored in data (it differs between computers)
--   LIVE    reads the real fort into a state and checks it with the rules
--   CUT     cuts the plan off behind the current action and drops its modules, once a free roof strut for APPEND is found
--           (until then the plan goes on; without one in TIMEOUT seconds it is never cut)
--   APPEND  appends two storeys with own node ids (from 50000) to the end of Fort and waits until they stand
--   LOSS    salvages the lower storey's first node and waits until everything stands again
--   STATE   Fort and data side by side every 15 s; SEEK the same before and after a jump in a replay
-- The probe's memory is data.CAI.dynp, so it goes back with data in a replay.

local FIRST_ID = 50000
local TIMEOUT = 200                 -- seconds to wait for APPEND and LOSS

local function note(text) CAI_Log("DYNP " .. text) end
local function xy(p) return { x = p.x, y = p.y } end
local function at(p) return string.format("(%d,%d)", math.floor(p.x + 0.5), math.floor(p.y + 0.5)) end
local function gap(a, b) return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end
local function code(r) return tostring(r) .. ":" .. tostring(type(CS) == "table" and CS[r]) end
local function money()
	local r = GetTeamResources(teamId)
	return r.metal or 0, r.energy or 0
end

-- the own fort as the game has it: links { a, b, mat, stress, device }, nodes id -> position, ids sorted
local found
function CAI_DynProbeLink(nodeA, nodeB, saveName, relativeHealth, stress, segmentsOnFire, deviceId)
	found[#found + 1] = { a = nodeA, b = nodeB, mat = saveName, stress = stress or 0, device = deviceId or 0 }
	return true
end
local function readFort()
	found = {}
	EnumerateLinks(teamId, "CAI_DynProbeLink", 1, 1, "", false)
	local pos, ids = {}, {}
	for _, l in ipairs(found) do
		for _, n in ipairs({ l.a, l.b }) do
			if pos[n] == nil then
				pos[n] = xy(NodePosition(n))
				ids[#ids + 1] = n
			end
		end
	end
	table.sort(ids)
	return found, pos, ids
end

-- own actions in Fort
local function ownActions()
	local n = 0
	for _, a in ipairs(Fort or {}) do
		if (a.OriginalNodeBId or 0) >= FIRST_ID then n = n + 1 end
	end
	return n
end
local function fortState(what)
	local s = data.CAI and data.CAI.dynp
	note(what .. " replay=" .. tostring(type(InReplay) == "function" and InReplay()) .. " time=" .. tostring(data.gameTime)
		.. " step=" .. tostring(s and s.n) .. " fort=" .. tostring(Fort and #Fort) .. " index=" .. tostring(data.fortIndex)
		.. " own=" .. ownActions() .. " remembered=" .. tostring(s and s.own or 0))
end

--------------------------------------------------------------------------------
-- GROUND

-- first rock below y0 at x
local function groundAt(x, y0)
	for y = y0 - 100, y0 + 250, 2 do
		if IsPointInGround(Vec3(x, y)) then return { x = x, y = y } end
	end
end

local function groundSpots()
	local _, pos, ids = readFort()
	local front, rear
	local dir = data.CAI.dynp.dir
	for _, n in ipairs(ids) do
		if IsFoundation(n) then
			if front == nil or dir * (pos[n].x - pos[front].x) > 0 then front = n end
			if rear == nil or dir * (pos[n].x - pos[rear].x) < 0 then rear = n end
		end
	end
	local spots = {}
	local function side(name, base, sign, reach)
		if base == nil then return end
		-- the foundation itself and the lowest node above it that is no foundation, within 160
		local above
		for _, n in ipairs(ids) do
			local p = pos[n]
			if not IsFoundation(n) and gap(p, pos[base]) < 160 and p.y < pos[base].y - 40 and (above == nil or p.y > pos[above].y) then above = n end
		end
		for _, src in ipairs({ above or base, base }) do
			for _, dx in ipairs(reach) do
				local g = groundAt(pos[base].x + sign * dx, pos[base].y)
				if g and gap(g, pos[src]) >= 40 and gap(g, pos[src]) <= 215 then
					spots[#spots + 1] = { side = name, from = src, foundation = src == base, x = g.x, y = g.y }
				end
			end
			if above == nil then break end
		end
	end
	side("front", front, dir, { 30, 45, 55 })
	side("rear", rear, -dir, { 60, 80, 140 })
	return spots
end

local function groundStep(s)
	if s.spots == nil then
		s.spots, s.spot = groundSpots(), 1
		note("GROUND spots=" .. #s.spots)
	end
	if s.made then
		local id = s.made
		s.made = nil
		if NodeExists(id) then
			note("GROUND later " .. id .. " foundation=" .. tostring(IsFoundation(id)) .. " at=" .. at(NodePosition(id)))
			data.ExpectedNodeDestroy[id] = true
			DestroyNode(teamId, id)
		else
			note("GROUND later " .. id .. " gone")
		end
		return false
	end
	local p = s.spots[s.spot]
	if p == nil then return true end
	s.spot = s.spot + 1
	if not NodeExists(p.from) then return false end
	local from = NodePosition(p.from)
	local m0, e0 = money()
	data.CreatingNode = true            -- as ExecuteFortAction does: OnNodeCreated must not map it
	local r = CreateNode(teamId, "bracing", p.from, Vec3(p.x, p.y))
	data.CreatingNode = false
	local m1, e1 = money()
	local snapped = type(GetCreateNodeGroundSnap) == "function" and GetCreateNodeGroundSnap()
	note(string.format("GROUND %s from=%s%s to=%s dist=%d result=%s snap=%s block=%s cost=%.1f/%.1f", p.side, at(from),
		p.foundation and "F" or "", at(p), math.floor(gap(from, p) + 0.5), r >= 0 and "node " .. r or code(r), tostring(snapped),
		tostring(GetPosGroundBlockIndex(Vec3(p.x, p.y))), m0 - m1, e0 - e1))
	if r >= 0 then s.made = r end
	return false
end

--------------------------------------------------------------------------------
-- TIME and LIVE

local frameStart, frameName     -- not in data: real time
function CAI_DynProbeNextFrame()
	if frameStart then note(string.format("TIME %s next call after %.1f ms", frameName, (GetRealTime() - frameStart) * 1000)) end
	frameStart = nil
end

local function measure(name, n, f)
	local t0 = GetRealTime()
	for _ = 1, n do f() end
	local ms = (GetRealTime() - t0) * 1000
	note(string.format("TIME %s runs=%d total=%.1f ms each=%.3f ms", name, n, ms, n > 0 and ms / n or 0))
	-- if the clock stands still within a frame, the next call shows the time
	frameStart, frameName = t0, name
	ScheduleCall(0.04, CAI_DynProbeNextFrame)
end

-- the live fort as a state for ai/rules.lua (every strut counts as built before the weapons)
local function liveState()
	local links, pos = readFort()
	local st = { pos = pos, links = {}, byKey = {}, devices = {}, ground = {} }
	local top = 0
	for i, l in ipairs(links) do
		local key = CAI_Rules.key(l.a, l.b)
		if st.byKey[key] == nil then
			local e = { key = key, mat = l.mat, a = l.a, b = l.b, k = i }
			st.byKey[key] = e
			st.links[#st.links + 1] = e
		end
		if l.device > 0 then
			st.devices[#st.devices + 1] = { name = GetDeviceType(l.device), a = l.a, b = l.b, t = GetDeviceLinkPosition(l.device), key = key, k = #links + i }
		end
		top = math.max(top, math.abs(l.stress))
	end
	return st, top
end

local function timeStep(s)
	local R = CAI_Rules
	if R == nil then
		note("TIME ai/rules.lua not loaded")
		return true
	end
	s.time = (s.time or 0) + 1
	local opts = { dir = s.dir }
	if s.time == 1 then
		measure("nothing", 0, function() end)
	elseif s.time == 2 then
		measure("build_state of " .. #Fort .. " actions", 20, function() R.build_state(Fort) end)
	elseif s.time == 3 then
		local st = R.build_state(Fort)
		measure("check_state of " .. #st.links .. " struts " .. #st.devices .. " devices", 5, function() R.check_state(st, opts) end)
	elseif s.time == 4 or s.time == 5 then
		local st = R.build_state(Fort)
		for _, d in ipairs(st.devices) do
			if R.DIRECT[d.name] and st.pos[d.a] and st.pos[d.b] then
				local p = R.point(st.pos, d.a, d.b, d.t)
				if s.time == 4 then
					measure("fire_blockers " .. d.name, 200, function() R.fire_blockers(st, d.name, p, d.k, s.dir) end)
				else
					measure("aim_window " .. d.name, 10, function() R.aim_window(st, d.name, p, d.k, s.dir) end)
				end
				break
			end
		end
	elseif s.time == 6 then
		measure("live fort read", 10, liveState)
	else
		local st, stress = liveState()
		local errors, warnings = R.check_state(st, opts)
		note(string.format("LIVE struts=%d devices=%d stress=%.2f errors=%d warnings=%d", #st.links, #st.devices, stress, #errors, #warnings))
		for i = 1, math.min(3, #errors) do note("LIVE error " .. errors[i].text) end
		return true
	end
	return false
end

--------------------------------------------------------------------------------
-- CUT, APPEND, LOSS

local function cutPlan()
	local before, keep = #Fort, data.fortIndex
	-- the struts after the current action still brace what stands
	while Fort[keep] and Fort[keep].Type == CREATE_LINK do keep = keep + 1 end
	for k = #Fort, keep, -1 do table.remove(Fort, k) end
	for k in pairs(data.Rebuild) do
		if k >= keep then data.Rebuild[k] = nil end
	end
	if data.CAIModules then data.CAIModules.list = {} end
	note("CUT fort=" .. before .. "->" .. #Fort .. " index=" .. tostring(data.fortIndex))
end

-- a level strut without a device, both ends held by another strut, and nothing above it for 250: the highest one, then the rearmost
local function roof(dir)
	local links, pos, ids = readFort()
	local best, bestA, bestB
	for _, l in ipairs(links) do
		local a, b = l.a, l.b
		if dir * (pos[a].x - pos[b].x) < 0 then a, b = b, a end          -- b: the rear one
		local pa, pb = pos[a], pos[b]
		if l.device == 0 and l.mat ~= "rope" and math.abs(pa.y - pb.y) < 12 and gap(pa, pb) > 60 and gap(pa, pb) < 160
			and ActualToOriginal(a) and ActualToOriginal(b) and NodeLinkCount(a) > 1 and NodeLinkCount(b) > 1 then
			local top, free = math.min(pa.y, pb.y), true
			for _, n in ipairs(ids) do
				local p = pos[n]
				if p.x > math.min(pa.x, pb.x) - 60 and p.x < math.max(pa.x, pb.x) + 60 and p.y < top - 15 and p.y > top - 260 then free = false end
			end
			for y = 20, 220, 20 do
				if IsPointInGround(Vec3(pa.x, top - y)) or IsPointInGround(Vec3(pb.x, top - y)) then free = false end
			end
			local score = -top - 0.01 * dir * (pa.x + pb.x)
			if free and (best == nil or score > best) then best, bestA, bestB = score, a, b end
		end
	end
	return bestA, bestB
end

local function appendStoreys(s, a, b)
	local ids = { ActualToOriginal(a), ActualToOriginal(b) }
	local pos = { xy(NodePosition(a)), xy(NodePosition(b)) }
	for k = 1, 4 do
		ids[k + 2] = FIRST_ID + k - 1
		pos[k + 2] = { x = pos[k].x, y = pos[k].y - 100 }
	end
	local function node(i, j)
		Fort[#Fort + 1] = { Type = CREATE_NODE, OriginalNodeAId = ids[i], PosA = xy(pos[i]), OriginalNodeBId = ids[j], NewNodePos = xy(pos[j]),
			MaterialSaveName = "bracing", Line = 0 }
	end
	local function link(i, j, mat)
		Fort[#Fort + 1] = { Type = CREATE_LINK, OriginalNodeAId = ids[i], PosA = xy(pos[i]), OriginalNodeBId = ids[j], PosB = xy(pos[j]),
			MaterialSaveName = mat or "bracing", Line = 0 }
	end
	s.first = #Fort + 1
	for floor = 0, 2, 2 do
		node(1 + floor, 3 + floor)
		link(3 + floor, 2 + floor, "backbracing")
		node(2 + floor, 4 + floor)
		link(3 + floor, 4 + floor)
	end
	Fort[#Fort + 1] = { Type = CREATE_DEVICE, OriginalNodeAId = ids[5], OriginalNodeBId = ids[6], LinkT = 0.5, DeviceSaveName = "sandbags", Line = 0 }
	s.last = #Fort
	s.own = ownActions()
	note("APPEND on " .. ids[1] .. "-" .. ids[2] .. " " .. at(pos[1]) .. at(pos[2]) .. " actions=" .. s.first .. ".." .. s.last
		.. " index=" .. tostring(data.fortIndex))
end

-- how much of the own part stands: nodes, struts, device; and what is queued for rebuilding
local function ownStanding(s)
	local map, nodes, links, device, queued = data.OriginalToActual, 0, 0, 0, 0
	for k = s.first, s.last do
		local a = Fort[k]
		if a == nil then return "Fort shorter than remembered", false end
		local na, nb = map[a.OriginalNodeAId], map[a.OriginalNodeBId]
		local linked = na and nb and NodeExists(na) and NodeExists(nb) and IsNodeLinkedTo(na, nb)
		if a.Type == CREATE_DEVICE then
			if linked and (GetDeviceIdOnPlatform(na, nb) or -1) > 0 then device = device + 1 end
		elseif linked then
			links = links + 1
			if a.Type == CREATE_NODE then nodes = nodes + 1 end
		end
		if data.Rebuild[k] then queued = queued + 1 end
	end
	return string.format("nodes=%d/4 struts=%d/8 device=%d/1 queued=%d index=%d/%d", nodes, links, device, queued, data.fortIndex, #Fort),
		nodes == 4 and links == 8 and device == 1
end

local function waitStep(s, name)
	s.wait = (s.wait or 0) + 1
	local text, done = ownStanding(s)
	if text ~= s.lastText or done or s.wait >= TIMEOUT then
		s.lastText = text
		note(name .. " " .. text .. " after " .. s.wait .. " s" .. (done and " COMPLETE" or s.wait >= TIMEOUT and " TIMEOUT" or ""))
	end
	return done or s.wait >= TIMEOUT
end

--------------------------------------------------------------------------------

local PHASES = {
	groundStep,
	timeStep,
	function(s)
		-- the plan is only cut once there is a place for the storeys: without one the AI would have nothing left to build
		local a, b = roof(s.dir)
		if a then
			cutPlan()
			appendStoreys(s, a, b)
			return true
		end
		s.search = (s.search or 0) + 1
		if s.search == 1 or s.search % 30 == 0 then note("APPEND no free roof strut yet, the plan goes on, after " .. s.search .. " s") end
		if s.search >= TIMEOUT then
			note("APPEND given up, plan not cut")
			s.phase = 99
			return true
		end
		return false
	end,
	function(s) return waitStep(s, "APPEND") end,
	-- the storeys are finished and stand for a while before the loss
	function(s)
		s.calm = (s.calm or 0) + 1
		return s.calm >= 15
	end,
	function(s)
		local id = data.OriginalToActual[FIRST_ID]
		if id == nil or not NodeExists(id) then
			note("LOSS node " .. FIRST_ID .. " does not stand")
			s.phase = 99
			return true
		end
		note("LOSS salvaging node " .. FIRST_ID .. " (" .. id .. ")")
		DestroyNode(teamId, id)
		s.wait, s.lastText, s.gone = 0, nil, nil
		return true
	end,
	-- first the salvage, then the rebuild
	function(s)
		local _, done = ownStanding(s)
		if not s.gone then
			s.wait = s.wait + 1
			if not done then s.gone = true elseif s.wait < 30 then return false end
			note("LOSS noticed=" .. tostring(s.gone) .. " after " .. s.wait .. " s")
			if not s.gone then return true end
			return false
		end
		return waitStep(s, "LOSS")
	end,
}

function CAI_DynProbeStep()
	if data.CAI == nil or data.gameEnded then return end
	local s = data.CAI.dynp
	if s == nil then
		s = { n = 0, phase = 1, dir = enemyTeamId == 1 and -1 or 1 }
		-- the enemy's reactor tells the side (maps and forts may be mirrored)
		local side = enemyTeamId
		for i = 0, GetDeviceCountSide(side) - 1 do
			local id = GetDeviceIdSide(side, i)
			if GetDeviceType(id) == "reactor" then
				local _, pos, ids = readFort()
				if ids[1] then s.dir = GetDevicePosition(id).x > pos[ids[1]].x and 1 or -1 end
				break
			end
		end
		data.CAI.dynp = s
		note("ON dir=" .. s.dir)
	end
	s.n = s.n + 1
	if s.n % 15 == 0 then fortState("STATE") end
	local f = PHASES[s.phase]
	if f and not s.failed then
		local ok, done = pcall(f, s)
		if not ok then
			note("ERROR phase " .. s.phase .. ": " .. tostring(done))
			s.phase = s.phase + 1
			-- without the appended storeys the later steps have nothing to look at
			if s.phase > 3 and not s.last then s.phase = 99 end
		elseif done then
			s.phase = s.phase + 1
		end
		if PHASES[s.phase] == nil then
			s.failed = true
			note("DONE after " .. s.n .. " s")
		end
	end
	ScheduleCall(1, CAI_DynProbeStep)
end

for _, name in ipairs({ "OnPreSeek", "OnSeek", "OnSeekStart" }) do
	local base = _G and _G[name]
	local function hook()
		if base then base() end
		pcall(fortState, "SEEK " .. name)
	end
	if name == "OnPreSeek" then OnPreSeek = hook elseif name == "OnSeek" then OnSeek = hook else OnSeekStart = hook end
end
