-- The dynamic fort's engine probe (ai/dynprobe.lua): Vanilla's starting fort for team 102, mirrored, in a small mocked
-- game that builds one Fort action per second. Arguments: "norebuild" lost parts stay lost (the probe has
-- to time out), "blocked" no free roof strut at first, "blocked forever" never.
rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil
CREATE_NODE, DESTROY_NODE, CREATE_LINK, DESTROY_LINK, CREATE_DEVICE, DESTROY_DEVICE = 1, 2, 3, 4, 5, 6
MAX_SIDES = 100; teamId = 102; enemyTeamId = 1
CS = { [-6] = "CS_OBSTRUCTION" }
local rebuild = arg[1] ~= "norebuild"
local time, real = 0, 0
function Log(s) print(s) end
function CAI_Log(s) print("[CAI] T102 " .. s) end
function Vec3(x, y) return { x = x, y = y } end
function GetRealTime() real = real + 0.001; return real end
function InReplay() return false end
local calls = {}
function ScheduleCall(t, f) calls[#calls + 1] = { at = time + t, f = f } end
function GetTeamResources() return { metal = 500, energy = 1000 } end
-- Vanilla's starting fort from its .spr (spr.py), mirrored: 19 nodes, 36 struts
local pos, fixed, links, nextId = {}, {}, {}, 100
for id, p in pairs({
	[40] = { 2900, 700 },
	[41] = { 2898, 602 },
	[42] = { 3001, 700 },
	[43] = { 2998, 602 },
	[44] = { 3100, 700 },
	[45] = { 3098, 602 },
	[46] = { 2896, 504 },
	[47] = { 2996, 503 },
	[48] = { 3096, 502 },
	[49] = { 3200, 700 },
	[50] = { 2894, 405 },
	[51] = { 2994, 404 },
	[52] = { 3094, 403 },
	[53] = { 2943, 306 },
	[54] = { 3093, 304 },
	[55] = { 2941, 206 },
	[56] = { 3091, 204 },
	[57] = { 2845, 304 },
	[58] = { 2844, 204 },
}) do
	pos[id] = { x = p[1], y = p[2] }; fixed[id] = p[2] == 700
end
local devices = {}
local function find(a, b)
	for i, l in ipairs(links) do if (l[1] == a and l[2] == b) or (l[1] == b and l[2] == a) then return l, i end end
end
local function join(a, b, m) if not find(a, b) then links[#links + 1] = { a, b, m, 0 } end end
for i, l in ipairs({
	{ 40, 41, "armour" }, { 40, 43, "bracing" }, { 41, 43, "bracing", "store" }, { 41, 46, "armour" }, { 42, 43, "bracing" },
	{ 42, 45, "bracing" }, { 43, 45, "bracing", "battery" }, { 43, 46, "backbracing" }, { 43, 47, "bracing" }, { 44, 45, "backbracing" },
	{ 45, 47, "backbracing" }, { 45, 48, "bracing" }, { 45, 49, "backbracing" }, { 46, 47, "bracing", "machinegun" }, { 46, 50, "door" },
	{ 47, 48, "bracing" }, { 47, 50, "backbracing" }, { 47, 51, "bracing" }, { 48, 51, "bracing" }, { 48, 52, "bracing" },
	{ 50, 51, "bracing" }, { 50, 53, "armour" }, { 57, 50, "armour" }, { 51, 52, "bracing" }, { 51, 53, "bracing" },
	{ 51, 54, "backbracing" }, { 52, 54, "bracing" }, { 53, 54, "bracing", "reactor" }, { 53, 55, "armour" }, { 57, 53, "bracing" },
	{ 54, 55, "backbracing" }, { 54, 56, "bracing" }, { 55, 56, "bracing" }, { 55, 57, "bracing" }, { 58, 55, "bracing" },
	{ 58, 57, "armour" },
}) do
	join(l[1], l[2], l[3])
	if l[4] then devices[i] = l[4]; links[#links][4] = i end
end
-- "blocked": a mast on the roof until second 60, so that there is no free roof strut
if arg[1] == "blocked" then
	pos[99] = { x = 3000, y = 100 }; join(55, 99, "bracing"); join(56, 99, "bracing")
end
function NodePosition(id) return pos[id] end
function NodeExists(id) return pos[id] ~= nil end
function IsFoundation(id) return fixed[id] or false end
function NodeLinkCount(id) local n = 0; for _, l in ipairs(links) do if l[1] == id or l[2] == id then n = n + 1 end end return n end
function IsNodeLinkedTo(a, b) return find(a, b) ~= nil end
function GetDeviceIdOnPlatform(a, b) local l = find(a, b); return l and l[4] > 0 and l[4] or -1 end
function GetDeviceType(id) return devices[id] end
function GetDeviceLinkPosition() return 0.5 end
function GetDevicePosition() return { x = -2900, y = 300 } end
function GetDeviceCountSide(side) return side == 1 and 1 or 0 end
function GetDeviceIdSide() return 1 end
function EnumerateLinks(team, f)
	for _, l in ipairs(links) do if not _G[f](l[1], l[2], l[3], 1, 0.1, 0, l[4]) then break end end
end
-- rock: level at 700 behind the fort (takes foundations), falling off in front of it (does not)
function IsPointInGround(p) return p.y >= (p.x >= 2900 and 700 or 700 + (2900 - p.x) * 2) end
function GetPosGroundBlockIndex(p) return p.x >= 2900 and 1 or 7 end
local snap
function GetCreateNodeGroundSnap() return snap end
function CreateNode(team, mat, from, p)
	snap = IsPointInGround(p)
	if snap and p.x < 2900 then return -6 end          -- as in the match of 27.12.2026
	nextId = nextId + 1
	pos[nextId] = { x = p.x, y = p.y }; fixed[nextId] = snap
	join(from, nextId, mat)
	return nextId
end
function DestroyNode(team, id)
	pos[id] = nil
	for i = #links, 1, -1 do if links[i][1] == id or links[i][2] == id then table.remove(links, i) end end
	if data.ExpectedNodeDestroy[id] then return end
	for o, a in pairs(data.OriginalToActual) do if a == id then data.OriginalToActual[o] = nil end end
	for k, a in ipairs(Fort) do
		if rebuild and k < data.fortIndex and (data.OriginalToActual[a.OriginalNodeAId] == nil or data.OriginalToActual[a.OriginalNodeBId] == nil) then
			data.Rebuild[k] = true
		end
	end
end
function ActualToOriginal(id) for o, a in pairs(data.OriginalToActual) do if a == id then return o end end end
local function execute(a)
	local map = data.OriginalToActual
	local na = map[a.OriginalNodeAId]
	if na == nil then return false end
	if a.Type == CREATE_NODE and map[a.OriginalNodeBId] == nil then
		map[a.OriginalNodeBId] = CreateNode(102, a.MaterialSaveName, na, { x = pos[na].x + a.NewNodePos.x - a.PosA.x, y = pos[na].y + a.NewNodePos.y - a.PosA.y })
	elseif map[a.OriginalNodeBId] == nil then
		return false
	elseif a.Type == CREATE_DEVICE then
		local l = find(na, map[a.OriginalNodeBId])
		if l == nil then return false end
		if l[4] == 0 then nextId = nextId + 1; devices[nextId] = a.DeviceSaveName; l[4] = nextId end
	else
		join(na, map[a.OriginalNodeBId], a.MaterialSaveName)
	end
	return true
end
local function build()
	for k = 1, #Fort do
		if data.Rebuild[k] then if execute(Fort[k]) then data.Rebuild[k] = nil end return end
	end
	local a = Fort[data.fortIndex]
	if a and execute(a) then data.fortIndex = data.fortIndex + 1 end
end
data = { OriginalToActual = {}, Rebuild = {}, ExpectedNodeDestroy = {}, CAI = {}, CAIModules = { list = { {}, {} } }, fortIndex = 1, gameTime = 0 }
for id in pairs(pos) do data.OriginalToActual[id] = id end
-- the plan: a sniper on the starting fort's floor, and 60 actions that are never reached
Fort = {
	{ Type = CREATE_LINK, OriginalNodeAId = 41, PosA = pos[41], OriginalNodeBId = 47, PosB = pos[47], MaterialSaveName = "bracing" },
	{ Type = CREATE_LINK, OriginalNodeAId = 41, PosA = pos[41], OriginalNodeBId = 43, PosB = pos[43], MaterialSaveName = "bracing" },
	{ Type = CREATE_DEVICE, OriginalNodeAId = 41, OriginalNodeBId = 43, LinkT = 0.5, DeviceSaveName = "sniper" },
}
for k = 4, 62 do Fort[k] = { Type = CREATE_LINK, OriginalNodeAId = 900, OriginalNodeBId = 901, MaterialSaveName = "bracing" } end
Fort[4] = { Type = CREATE_DEVICE, OriginalNodeAId = 900, OriginalNodeBId = 901, LinkT = 0.5, DeviceSaveName = "store" }
function OnSeek() print("base OnSeek") end
dofile("mods/fort9000dev/ai/rules.lua")
dofile("mods/fort9000dev/ai/dynprobe.lua")
ScheduleCall(1, CAI_DynProbeStep)
for _ = 1, 400 do
	time = time + 1; data.gameTime = time
	if time == 60 and pos[99] and arg[2] ~= "forever" then DestroyNode(102, 99) end
	build()
	local due = calls
	calls = {}
	for _, c in ipairs(due) do if c.at <= time then c.f() else calls[#calls + 1] = c end end
end
OnPreSeek(); OnSeek(); OnSeekStart()
print("plan left=" .. #Fort)
print("modules left=" .. #data.CAIModules.list .. " extra nodes=" .. (function() local n = 0; for id in pairs(pos) do if id > 100 then n = n + 1 end end return n end)())
-- everything the probe remembers goes into the saved game: plain values and tables only
local function plain(t) for _, v in pairs(t) do if type(v) == "function" or type(v) == "userdata" or (type(v) == "table" and not plain(v)) then return false end end return true end
print("memory plain=" .. tostring(plain(data.CAI.dynp)) .. " scheduled=" .. #calls)
