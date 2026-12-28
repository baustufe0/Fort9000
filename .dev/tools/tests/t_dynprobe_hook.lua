-- ai.lua loads the dynamic fort's probe only when EngineProbe = { Dynamic = true } is set (argument "on"), and starts it once.
MAX_SIDES = 100; teamId = 102; enemyTeamId = 1
data = { OffensiveFireProbability = { cannon = 0.8 }, AntiAirFireProbability = { machinegun = 0.7 } }
HeavyArmsPriorities = { "cannon" }; SmallArmsPriorities = { "sniper" }
function Log(s) print(s) end
function GetRandomInteger(a, b) return a end
local started = 0
function ScheduleCall(t, f) if f == CAI_DynProbeStep then started = started + 1 end end
function ScheduledCallCountOfFunc(f) return f == CAI_DynProbeStep and started or 0 end
local base = dofile
function dofile(path)
  local r = base(path)
  if string.find(path, "ai/fortplans.lua", 1, true) then FortPlanConfig.EngineProbe = arg[1] == "on" and { Dynamic = true } or nil end
  return r
end
dofile("ai/forts/vanilla/mid/fort-t1f1-Template-1.lua")
dofile("mods/fort9000dev/ai/ai.lua")
CAI_EngineProbeTick(5); CAI_EngineProbeTick(10)
print("rules=" .. type(CAI_Rules) .. " probe=" .. type(CAI_DynProbeStep) .. " started=" .. started)
