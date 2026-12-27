-- HeavyHold: while no heavy weapon stands and a heavy module waits for its price, the plan's new nodes and devices wait
-- (Stalactites-5 2v2, 15.11.2026: plant ~370 s, the plan spent the metal until 470 s, first laser placed at 529 s)
rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil
MAX_SIDES = 100; teamId = 102; enemyTeamId = 1
data = { OffensiveFireProbability = { cannon = 0.8 }, AntiAirFireProbability = { machinegun = 0.7 } }
HeavyArmsPriorities = { "cannon" }; SmallArmsPriorities = { "sniper" }
local logs = {}
function Log(s) logs[#logs + 1] = s end
function ScheduleCall() end
function ScheduledCallCountOfFunc() return 0 end
local res = { metal = 200, energy = 4000 }
function GetTeamResources() return res end
function Load() end
function MirrorFort() end
function OnWeaponFired() end
function OnDeviceDestroyed() end
local executed = 0
function ExecuteFortAction(action, index) executed = executed + 1; return true end
dofile("mods/fort9000dev/ai/ai.lua")
local function grep(p) local n = 0; for _, l in ipairs(logs) do if l:find(p, 1, true) then n = n + 1 end end; return n end
Fort = { { Type = CREATE_NODE }, { Type = CREATE_LINK }, { Type = CREATE_DEVICE, DeviceSaveName = "sandbags" },
         { Type = CREATE_DEVICE, DeviceSaveName = "mine" }, { Type = CREATE_DEVICE, DeviceSaveName = "store" },
         { Type = CREATE_DEVICE, DeviceSaveName = "machinegun", CAIModule = "antiair" } }
data.fortIndex = 1
data.CAI = {}
print("heavy module: " .. tostring(CAI_ModuleHeavy({ actions = { { DeviceSaveName = "cannon20mm" } } }))
	.. " eco module: " .. tostring(CAI_ModuleHeavy({ actions = { { DeviceSaveName = "store" } } })))
-- no module waiting: nothing held
CAI_UpdateHeavyHold(400)
local r = ExecuteFortAction(Fort[1], 1)
print("no wait: node " .. tostring(r))
-- heavy1 waits for its price
data.CAI.heavyHoldFor = "heavy1"
CAI_UpdateHeavyHold(405)
local function held(k) data.fortIndex = k; local a, b = ExecuteFortAction(Fort[k], k); return (not a and b) and "held" or "on" end
print("hold: node " .. held(1) .. " link " .. held(2) .. " sandbags " .. held(3) .. " mine " .. held(4)
	.. " store " .. held(5) .. " module " .. held(6))
data.fortIndex = 1
local a1, b1 = ExecuteFortAction(Fort[1], 7)
print("rebuild of another action: " .. tostring(a1))
print("log on: " .. grep("HEAVY_HOLD on"))
-- after MaxSeconds the plan gets FreeSeconds, then the hold comes back
CAI_UpdateHeavyHold(525)
print("free: node " .. held(1) .. " log " .. grep("HEAVY_HOLD free"))
CAI_UpdateHeavyHold(540)
print("still free at 540: node " .. held(1))
CAI_UpdateHeavyHold(556)
print("again at 556: node " .. held(1))
-- the module went in: off
data.CAI.heavyHoldFor = nil
CAI_UpdateHeavyHold(560)
print("off: node " .. held(1) .. " log " .. grep("HEAVY_HOLD off"))
-- disabled
Strategy.HeavyHold = { Enabled = false }
data.CAI.heavyHoldFor = "heavy1"; data.CAI.heavyHoldFree = nil
CAI_UpdateHeavyHold(600)
print("disabled: node " .. held(1))
-- CAI_UpdateModules sets it: heavy1 (Tech, Afford) with the plant standing and 200 metal for a 600-metal 20mm
Strategy.HeavyHold = nil
data.CAI = { ticks = 100 }
local devs = { [11] = "factory" }
function GetDeviceCountSide() return 1 end
function GetDeviceIdSide(side, i) return 11 end
function GetDeviceType(id) return devs[id] end
function GetDeviceTeamId(id) return teamId end
function IsDeviceFullyBuilt() return true end
function GetDeviceCost(name) return { metal = 600, energy = 4000 } end
data.fortIndex = 1
data.CAIModules = { list = { { name = "heavy1", trigger = { Tech = true, Afford = true }, requires = 0, repeats = 0, cooldown = 0,
	actions = { { Type = CREATE_DEVICE, DeviceSaveName = "cannon20mm" } } } } }
local ok, err = pcall(CAI_UpdateModules)
print("modules: ok=" .. tostring(ok) .. (ok and "" or " " .. tostring(err)) .. " for=" .. tostring(data.CAI.heavyHoldFor))
res = { metal = 600, energy = 4000 }
data.CAI.heavyHoldFor = nil
pcall(CAI_UpdateModules)
print("affordable: for=" .. tostring(data.CAI.heavyHoldFor) .. " fired=" .. tostring(data.CAIModules.list[1].fired))
