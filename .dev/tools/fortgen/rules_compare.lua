-- Runs ai/rules.lua on the cases rules_compare.py wrote and prints every result, one per line.
-- lua5.1 rules_compare.lua <ai/rules.lua> <case file>
CREATE_NODE, DESTROY_NODE, CREATE_LINK, DESTROY_LINK, CREATE_DEVICE, DESTROY_DEVICE = 1, 2, 3, 4, 5, 6
local rulesFile, caseFile = arg[1], arg[2]
rawget = nil; rawset = nil; setmetatable = nil; getmetatable = nil    -- as in the game
dofile(rulesFile)
local R = CAI_Rules
function P(x, y) return { x = x, y = y } end

function Case(name, c)
	local function out(kind, text) print(name .. "|" .. kind .. "|" .. text) end
	local opts = { dir = c.dir, aim = c.aim, terrain = c.terrain }
	local errors, warnings = R.check_plan(c.actions, opts)
	for _, f in ipairs(errors) do out("E:" .. f.rule, f.text) end
	for _, f in ipairs(warnings) do out("W:" .. f.rule, f.text) end
	for _, f in ipairs(R.tech_hidden(c.actions, c.start)) do out("T:" .. f.rule, f.text) end
	-- the numbers behind the findings
	local st = R.build_state(c.actions)
	for i, d in ipairs(st.devices) do
		if st.pos[d.a] and st.pos[d.b] then
			local p = R.point(st.pos, d.a, d.b, d.t)
			if R.WEAPONS[d.name] then
				local n = {}
				for _, cautious in ipairs({ false, true }) do
					for _, b in ipairs(R.fire_blockers(st, d.name, p, d.k, c.dir, cautious)) do n[#n + 1] = string.format("%.3f", b.dist) end
					n[#n + 1] = "/"
				end
				out("V", i .. " blockers " .. table.concat(n, " "))
			end
			if R.DIRECT[d.name] and c.full then
				local down, up = R.aim_window(st, d.name, p, d.k, c.dir)
				out("V", i .. " aim " .. down .. " " .. up .. " door " .. tostring(R.door_gap(st, d.name, p, d.k, c.dir)))
			end
			if R.TURBINES[d.name] then
				out("V", string.format("%d wind %.4f %.4f", i, R.wind_rays(st, R.turbine_hub(p), c.terrain)))
			end
		end
	end
	if c.full then
		local depth, ids = R.node_chains(c.actions, c.terrain), {}
		for id in pairs(depth) do ids[#ids + 1] = id end
		table.sort(ids)
		for i, id in ipairs(ids) do ids[i] = id .. ":" .. depth[id] end
		out("V", "chains " .. table.concat(ids, " "))
	end
end

dofile(caseFile)
