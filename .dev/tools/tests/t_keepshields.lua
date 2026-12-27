rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil
-- Keep shields (Stalactites-5, third match 14.11.2026): a shield a module put in comes back as a shield at once when
-- the built-in AI rebuilds its strut with the plan's material (the gallery post as background bracing, 143 s).
MAX_SIDES = 100
data = { OffensiveFireProbability = { cannon = 0.8 }, AntiAirFireProbability = { machinegun = 0.7 } }
HeavyArmsPriorities = { "cannon" }; SmallArmsPriorities = { "sniper" }
function Log(s) print(s) end
function GetRandomInteger(a, b, desc) return 1 end
function ScheduleCall() end
function ScheduledCallCountOfFunc() return 0 end
dofile("ai/forts/vanilla/mid/fort-t1f1-Template-1.lua")
dofile("mods/fort9000dev/ai/ai.lua")
dofile("mods/fort9000dev/fortplans/Stalactites/fort-t1f1-Stalactites-5.lua")
teamId = 101; enemyTeamId = 2
data.CAI = {}
local list = {}
for i, m in ipairs(FortModules) do list[i] = { name = m.Name, actions = m.Actions or {} } end
data.CAIModules = { list = list }
local shield
for _, m in ipairs(list) do
  if m.name == "shield1" then shield = m end
end
local a = shield.actions[1]
data.OriginalToActual = { [a.OriginalNodeAId] = 1177, [a.OriginalNodeBId] = 1180 }
local mats = { ["1177-1180"] = "backbracing" }
local calls = 0
function IsNodeLinkedTo(x, y) return mats[math.min(x, y) .. "-" .. math.max(x, y)] ~= nil end
function GetLinkMaterialSaveName(x, y) return mats[math.min(x, y) .. "-" .. math.max(x, y)] end
local fail = false
function CreateLink(team, mat, x, y)
  calls = calls + 1
  if fail then return -1 end
  mats[math.min(x, y) .. "-" .. math.max(x, y)] = mat
  return 0
end
CAI_KeepShields(5)
print("not fired: " .. mats["1177-1180"] .. " calls=" .. calls)
shield.fired = true
CAI_KeepShields(10)
print("fired, rebuilt as bracing: " .. mats["1177-1180"] .. " calls=" .. calls)
CAI_KeepShields(15)
print("already a shield: calls=" .. calls)
-- the strut gone: nothing to swap
mats["1177-1180"] = nil
CAI_KeepShields(20)
print("strut gone: calls=" .. calls)
-- back as bracing without the resources: tried every step, logged once
mats["1177-1180"] = "backbracing"
fail = true
CAI_KeepShields(25); CAI_KeepShields(30)
print("no resources: " .. mats["1177-1180"] .. " calls=" .. calls)
