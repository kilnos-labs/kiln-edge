-- SPDX-License-Identifier: GPL-3.0-or-later
-- kiln-edge: one line in a filament slot's menu with what the printer sets
-- when that filament is loaded, "Retraction 0.35 mm, PA 0.042". It only
-- reads: the values are the variables of Kiln Edge's Klipper macro (pa1-pa4,
-- retract1-retract4, -1 for nothing saved; retraction 1 when the printer
-- sets the retraction). HelixScreen shows a menu item's second line only on
-- a greyed item, so the item is always greyed: there is nothing to tap.
-- Without the macro (Kiln Edge off) the item is hidden.

local MACRO = "gcode_macro _KILN_EDGE_APPLY"
local values = nil

local fields = {"retraction"}
for n = 1, 4 do
    fields[#fields + 1] = "pa" .. n
    fields[#fields + 1] = "retract" .. n
end

helix.moonraker.subscribe({[MACRO] = fields}, function(status, snapshot)
    local s = status[MACRO]
    if snapshot then
        values = s
    elseif s then
        values = values or {}
        for k, v in pairs(s) do values[k] = v end
    end
end)

local function saved(name)
    local v = tonumber(values[name])
    return v and v >= 0 and v or nil
end

-- 0.35, 0.4, 0.042: no zeros at the end
local function short(v, decimals)
    return (string.format("%." .. decimals .. "f", v):gsub("0+$", ""):gsub("%.$", ""))
end

helix.ui.on("show_values", function(slot)
    local n = (slot.slot or -1) + 1
    if not values or (slot.unit or 0) ~= 0 or n < 1 or n > 4 then
        return false
    end
    local t, parts = helix.i18n.t, {}
    local retract, pa = saved("retract" .. n), saved("pa" .. n)
    if retract and tonumber(values.retraction) == 1 then
        parts[#parts + 1] = t("Retraction") .. " " .. short(retract, 3) .. " " .. t("mm")
    end
    if pa then
        parts[#parts + 1] = t("PA") .. " " .. short(pa, 4)
    end
    local text = #parts > 0 and table.concat(parts, ", ") or t("Not tuned: the printer's own values")
    return {visible = true, enabled = false, reason = text}
end)

-- never called: the item is always greyed; the manifest needs a handler
helix.ui.on("values", function() end)
