rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil
-- A jump in a replay puts data back but not Fort. Vanilla-8 (team 102, mirrored): key frames (copies of data) are taken after
-- every kind of change of Fort (module, socket weapon, socket given up, action out of its socket, a second module), then
-- the test jumps between them and compares the whole of Fort with what it was at that time.
MAX_SIDES = 100
data = { OffensiveFireProbability = { cannon = 0.8 }, AntiAirFireProbability = { machinegun = 0.7 }, Rebuild = {}, Frustration = {}, Devices = {} }
HeavyArmsPriorities = { "cannon" }; SmallArmsPriorities = { "sniper" }
function Log(s) if string.find(s, "FORT_RESTORE", 1, true) or string.find(s, "ERROR", 1, true) then print(s) end end
function GetRandomInteger(a, b, desc)
	if string.find(tostring(desc), "CAI plan", 1, true) then
		for _, m in pairs(CAI_Plan.maps) do for i, f in ipairs(m.list) do if f == "fort-t1f1-Vanilla-8.lua" then return i end end end
	end
	return a
end
function ScheduleCall() end
function ScheduledCallCountOfFunc() return 0 end
function GetTeamResources() return { metal = 0, energy = 0 } end
function GetDeviceCountSide() return 1 end
function GetDeviceIdSide() return 1 end
function GetDeviceType() return "reactor" end
local baseSeeks = 0
function OnSeek() baseSeeks = baseSeeks + 1 end
function Load() 
	for i = 1, 5 do table.insert(Fort, i, { Type = 3, MaterialSaveName = "bracing", ExistingFort = true }) end
	data.fortIndex = 6; enemyTeamId = 1
end
function OnWeaponFired() end
function OnDeviceDestroyed() end
function EnableHumanAssist() end
function MirrorFort(pivot, offset)
	for _, a in ipairs(Fort) do for _, k in ipairs({ "PosA", "PosB", "NewNodePos", "GroundPosition" }) do
		local p = a[k]; if p then p.x = 2 * pivot - p.x + offset.x; p.y = p.y + offset.y end
	end end
end
dofile("ai/forts/vanilla/mid/fort-t1f1-Template-1.lua")
dofile("mods/fort9000dev/ai/ai.lua")
FortPlanConfig.Force = nil; FortPlanConfig.EngineProbe = nil
teamId = 102
MirrorFort(0, { x = 2900 + FortPos.x, y = 700 - FortPos.y })
Load(true)

local function copy(v)
	if type(v) ~= "table" then return v end
	local t = {}
	for k, x in pairs(v) do t[k] = copy(x) end
	return t
end
local function text(v)
	if type(v) ~= "table" then return tostring(v) end
	local keys, parts = {}, {}
	for k in pairs(v) do keys[#keys + 1] = k end
	table.sort(keys, function(a, b) if type(a) == type(b) then return a < b end return type(a) == "number" end)
	for i, k in ipairs(keys) do parts[i] = tostring(k) .. "=" .. text(v[k]) end
	return "{" .. table.concat(parts, ",") .. "}"
end
local frames = {}
local function frame(name) frames[#frames + 1] = { name = name, data = copy(data), fort = text(Fort), n = #Fort } end

-- fires the first module not yet in
local function module()
	for _, m in ipairs(data.CAIModules.list) do
		if not m.fired then
			m.trigger = { Time = 0 }; m.requires = 0; m.replace = nil; m.retire = nil
			for _, o in ipairs(data.CAIModules.list) do if o ~= m and not o.fired then o.keep, o.trigger = o.trigger, { After = "nothing" } end end
			CAI_UpdateModules()
			for _, o in ipairs(data.CAIModules.list) do if o.keep then o.trigger, o.keep = o.keep, nil end end
			return
		end
	end
end
-- the sockets of the devices in Fort, in order
local function sockets()
	local names, seen = {}, {}
	for _, a in ipairs(Fort) do
		if a.Socket and a.Type == CREATE_DEVICE and not seen[a.Socket] then seen[a.Socket] = true; names[#names + 1] = a.Socket end
	end
	return names
end
local first, second
frame("load")
local steps = {
	-- modules until two sockets have a weapon in Fort
	{ "modules", function()
		for _ = 1, #data.CAIModules.list do if #sockets() < 2 then module() end end
		first, second = sockets()[1], sockets()[2]
		print("two sockets: " .. tostring(second ~= nil))
	end },
	{ "weapon", function() CAI_SocketSet(first, "cannon20mm") end },
	{ "give up", function() CAI_SocketRetire(first) end },
	{ "drop", function()
		-- a buzzsaw that shot itself out: its action leaves the socket
		for k, a in ipairs(Fort) do
			if a.Socket == second and a.Type == CREATE_DEVICE then
				data.Devices[77] = k
				data.CAI.buzzsaw = { types = { [a.DeviceSaveName] = true }, blades = {}, rearms = { [k] = 99 } }
				print("dropped: " .. tostring(CAI_BuzzsawLost(77)))
				return
			end
		end
	end },
	{ "second module", function() data.fortIndex = 20; module() end },
}
for _, s in ipairs(steps) do s[2](); frame(s[1]) end
local changed = 0
for i = 2, #frames do if frames[i].fort ~= frames[i - 1].fort then changed = changed + 1 end end
print("changes seen: " .. changed .. " of " .. #steps)

local bad, jumps = {}, 0
local function jump(to, from)
	data = copy(frames[to].data)
	OnSeek()
	jumps = jumps + 1
	if text(Fort) ~= frames[to].fort then bad[#bad + 1] = from .. "->" .. frames[to].name .. " (" .. #Fort .. " for " .. frames[to].n .. ")" end
end
for i = 1, #frames do for j = 1, #frames do
	jump(i, "any"); jump(j, frames[i].name)
end end
print("jumps: " .. jumps .. " wrong: " .. #bad .. (bad[1] and " first: " .. bad[1] or ""))
-- after a jump back the same match again must give the same Fort at every step
jump(1, "end")
local same = 0
for i, s in ipairs(steps) do s[2](); if text(Fort) == frames[i + 1].fort then same = same + 1 end end
print("played again: " .. same .. " of " .. #steps .. " same, base OnSeek called=" .. tostring(baseSeeks == jumps))
-- the AI turned into a player's assistant: nothing is restored any more
EnableHumanAssist()
local n = #Fort
OnSeek()
print("assistant: log=" .. tostring(data.CAIFortLog) .. " fort untouched=" .. tostring(#Fort == n))
