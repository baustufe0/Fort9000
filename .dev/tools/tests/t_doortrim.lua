rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil
-- Door trim (Stalactites-5, the user 14.11.2026): three door columns in front of C1 and D1, each an upper door at
-- barrel height and a lower piece; a piece stays a door only where the socket's weapon must shoot through. Team 102 stands mirrored at (2500, -1350); the enemy's
-- reactors: T101 level with it, T201 1200 lower and 1600 further. Expected segments from an independent Python model.
MAX_SIDES = 100
data = { OffensiveFireProbability = { cannon = 0.8 }, AntiAirFireProbability = { machinegun = 0.7 } }
HeavyArmsPriorities = { "cannon" }; SmallArmsPriorities = { "sniper" }
function Log(s) print(s) end
function GetRandomInteger(a, b, desc) return 1 end
function ScheduleCall() end
function ScheduledCallCountOfFunc() return 0 end
local res = { metal = 500, energy = 1000 }
function GetTeamResources() return res end
-- devices: side 2 own, side 1 the enemy's reactors
local dev = { [1] = { 1001, 1002 }, [2] = {} }
local dtype = { [1001] = "reactor", [1002] = "reactor" }
local dpos = { [1001] = { x = -2799, y = -998 }, [1002] = { x = -4399, y = 202 } }
function GetDeviceCountSide(side) return #(dev[side] or {}) end
function GetDeviceIdSide(side, i) return dev[side][i + 1] end
function GetDeviceType(id) return dtype[id] end
function GetDevicePosition(id) return dpos[id] end
dofile("ai/forts/vanilla/mid/fort-t1f1-Template-1.lua")
dofile("mods/fort9000dev/ai/ai.lua")
dofile("mods/fort9000dev/fortplans/Stalactites/fort-t1f1-Stalactites-5.lua")
teamId = 102; enemyTeamId = 1
data.CAI = {}
CAI_Plan.doorTrim = FortDoorTrim
CAI_Plan.stripFrame = { plan = { x = -2500, y = -1350 }, real = { x = 2500, y = -1350 }, mirrored = true }
-- the segments' nodes in the world (mirrored: x -> -x), 26 further out and 20 lower than the plan (where the game's
-- forts stand by the time a weapon is placed: more than the 25 a search by position covers); found by plan id
local DX, DY = 26, 20
local nodes, where, mats, byPlan = {}, {}, {}, {}
local function key(a, b) if a > b then a, b = b, a end return a .. "-" .. b end
local function nodeAt(x, y)
  local k = x .. "," .. y
  if byPlan[k] then return byPlan[k] end
  local id = 500 + #nodes
  nodes[#nodes + 1] = id
  where[id] = { x = -x + DX, y = y + DY }
  byPlan[k] = id
  return id
end
data.OriginalToActual = {}
for _, t in ipairs(FortDoorTrim) do
  -- as the plan builds them: the upper pieces doors, the lower ones armour
  for i, s in ipairs(t.Segs) do
    local a, b = nodeAt(s[1], s[2]), nodeAt(s[3], s[4])
    data.OriginalToActual[s[5]], data.OriginalToActual[s[6]] = a, b
    mats[key(a, b)] = i % 2 == 1 and "door" or "armour"
  end
end
function NodeCount(team) return #nodes end
function GetNodeId(team, i) return nodes[i + 1] end
function NodePosition(id) return where[id] end
function IsNodeLinkedTo(a, b) return mats[key(a, b)] ~= nil end
function GetLinkMaterialSaveName(a, b) return mats[key(a, b)] end
function CreateLink(team, mat, a, b) mats[key(a, b)] = mat; return -15 end
local function state(name)
  for _, t in ipairs(FortDoorTrim) do
    if t.Socket == name then
      local out = {}
      for _, s in ipairs(t.Segs) do
        out[#out + 1] = string.sub(mats[key(nodeAt(s[1], s[2]), nodeAt(s[3], s[4]))], 1, 1)
      end
      return table.concat(out)
    end
  end
end
local function place(id, w, x, y) dev[2][#dev[2] + 1] = id; dtype[id] = w; dpos[id] = { x = x, y = y } end
print("listed: " .. #CAI_Plan.doorTrim .. " " .. CAI_Plan.doorTrim[1].Socket .. " " .. #CAI_Plan.doorTrim[1].Segs)
for t = 10, 30, 5 do CAI_DoorTrim(t) end
print("empty sockets keep theirs: C1 " .. state("C1") .. " D1 " .. state("D1"))
-- a cannon on C1's floor (world x mirrored), both enemy reactors standing: window -5..10 (the shell's arc): every piece
-- but the front post's lower one
place(2001, "cannon", 2492 + DX, -637 + DY)
CAI_DoorTrim(75)
print("cannon, both targets: C1 " .. state("C1") .. " D1 " .. state("D1"))
-- the socket swaps to a laser, T201's reactor is gone: only the three upper doors, the lower pieces close one per step
dtype[2001] = "laser"
dev[1] = { 1001 }
CAI_DoorTrim(80)
print("laser, level target, one step: C1 " .. state("C1"))
CAI_DoorTrim(85)
print("laser, level target: C1 " .. state("C1"))
-- only the low reactor left and little metal: every lower piece opens at once
dev[1] = { 1002 }
res.metal = 50
CAI_DoorTrim(90)
print("laser, low target, no metal: C1 " .. state("C1"))
-- level again, 300 metal (under ArmourAbove): nothing closes
dev[1] = { 1001 }
res.metal = 300
CAI_DoorTrim(95)
print("level again, little metal: C1 " .. state("C1"))
-- a door near the window's edge stays open (CloseMargin; third match 14.11.2026: C1's lower piece closed and opened
-- again 55 s later, the window unchanged): with a margin of 20 degrees the level target closes nothing
res.metal = 500
local savedTrim = Strategy.DoorTrim
Strategy.DoorTrim = { Enabled = true, ArmourAbove = 400, Margin = 3, CloseMargin = 20, Shell = 6, Gravity = 981,
  Speed = { cannon = 6000, cannon20mm = 6000 }, MuzzleY = { cannon = 70, cannon20mm = 60, laser = 60 } }
CAI_DoorTrim(96)
CAI_DoorTrim(97)
print("near the edge, kept open: C1 " .. state("C1"))
Strategy.DoorTrim = savedTrim
-- D1: a 20mm on its floor, only the low reactor: every piece open
res.metal = 500
dev[1] = { 1002 }
place(2002, "cannon20mm", 2490 + DX, -372 + DY)
CAI_DoorTrim(100)
print("20mm in D1, low target: D1 " .. state("D1"))
-- the weapon of the row above (on C1's roof) is not C1's
dev[2] = { 2003 }; dtype[2003] = "cannon20mm"; dpos[2003] = { x = 2490 + DX, y = -767 + DY }
CAI_DoorTrim(105)
print("roof weapon: " .. tostring(data.CAI.doorTrim.C1))
-- without the plan's ids the nodes are not found (too far off): nothing changes
data.OriginalToActual = {}
dev[2] = { 2001 }; dtype[2001] = "laser"; dev[1] = { 1001 }
CAI_DoorTrim(110)
print("by position only: C1 " .. state("C1"))
-- MakeAINodesInSequence (every moved or mirrored fort) renumbers the plan's nodes; the door trim's ids follow:
-- the upper door of C1's front post ends on the node the plan creates at (-2368, -686)
AI_NODE_START = 30000
CAI_Plan.doorTrim = { { Socket = "C1", Pivot = FortDoorTrim[1].Pivot, Segs = { { unpack(FortDoorTrim[1].Segs[1]) } } } }
local before = CAI_Plan.doorTrim[1].Segs[1][6]
MakeAINodesInSequence()
local made
for _, a in ipairs(Fort) do
  if a.Type == CREATE_NODE and a.NewNodePos and a.NewNodePos.x == -2368 and a.NewNodePos.y == -686 then made = a.OriginalNodeBId end
end
print("renumbered: " .. tostring(before ~= made and CAI_Plan.doorTrim[1].Segs[1][6] == made) .. " " .. tostring(made))
