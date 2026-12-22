-- Runs helixscreen/kiln-edge/main.lua with a stand-in for HelixScreen's
-- API (only what the plugin uses, each call that a menu check may not make
-- an error) and prints what the slot menu's check answers.
-- usage: lua check.lua main.lua   (steps on stdin, one per line:
--        "snap k=v ...", "nosnap", "change k=v ...", "slot UNIT SLOT")
local handlers, feed = {}, nil
local MACRO = "gcode_macro _KILN_EDGE_APPLY"
helix = {
    ui = {on = function(name, fn) handlers[name] = fn end},
    i18n = {t = function(s) return s end},
    moonraker = {subscribe = function(objects, fn)
        assert(#objects[MACRO] <= 32)
        feed = fn
    end},
}
dofile(arg[1])
assert(handlers.values and handlers.show_values)
local function kv(s)
    local t = {}
    for k, v in s:gmatch("(%w+)=(%S+)") do t[k] = tonumber(v) end
    return t
end
for line in io.lines() do
    local cmd, rest = line:match("^(%S+)%s*(.*)$")
    if cmd == "snap" then feed({[MACRO] = kv(rest)}, true)
    elseif cmd == "nosnap" then feed({}, true)
    elseif cmd == "change" then feed({[MACRO] = kv(rest)}, false)
    else
        local u, s = rest:match("(%S+) (%S+)")
        local r = handlers.show_values({unit = tonumber(u), slot = tonumber(s)})
        if type(r) == "table" then
            assert(r.visible == true and r.enabled == false)
            print(r.reason)
        else
            print(tostring(r))
        end
    end
end
