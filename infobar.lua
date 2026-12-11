-- AV Display info bar for mpv: date, time and weather in a strip along the bottom (or top)
-- of the screen, on photos only. Hidden on videos and on web-page slides.
-- On the dashboard slide it draws a live clock in the dashboard's header instead, and the
-- seasonal decorations: strings of twinkling lights along the header and falling snow.
-- The weather text comes from the file weather.py writes; it is hidden when that is over
-- 3 hours old, so an old forecast never stays on screen.
--
-- Settings (passed by av-display as --script-opts=avdisplay-NAME=VALUE):
local opts = {
    weather_file = "/run/av-display/weather.txt",
    skip_dir = "/var/lib/av-display/pages/",   -- web-page snapshots: no bar
    position = "bottom",                       -- bottom or top
    clock24 = "no",
    bar = "yes",          -- the strip on photos (no = only the dashboard clock)
    dashboard = "",       -- the dashboard picture: gets the header clock
    decorations = "auto", -- on the dashboard: auto (lights and snow 1 Dec - 6 Jan), both,
                          -- lights, snow or none
    snowflakes = 60,
    logo = "",            -- the dashboard's logo: the top string of lights starts after it      -- how many (fewer = less work for a Pi 3)
}
require("mp.options").read_options(opts, "avdisplay")

local IMAGES = { jpg = true, jpeg = true, png = true, gif = true, bmp = true }
local overlay = mp.create_osd_overlay("ass-events")
local showing = false   -- false, "bar" or "clock"

local function weather()
    local f = io.open(opts.weather_file, "r")
    if not f then return "" end
    local fetched = tonumber(f:read("*l") or "")
    local text = f:read("*l") or ""
    f:close()
    if not fetched or os.time() - fetched > 3 * 3600 then return "" end
    return text
end

local function time_now()
    if opts.clock24 == "yes" then
        return os.date("%H:%M")
    end
    return (os.date("%I:%M %p"):gsub("^0", ""))
end

local function clock()
    local day = tonumber(os.date("%d"))
    return os.date("%A, %B ") .. day .. "     " .. time_now()
end

local function ass_escape(s)
    return (s:gsub("\\", "\\\\"):gsub("{", "\\{"):gsub("}", "\\}"))
end

local function draw()
    if not showing then
        overlay:remove()
        return
    end
    -- Lay out on a 1080-line canvas as wide as the screen's shape; mpv scales it to fit.
    local w, h = mp.get_osd_size()
    if not w or not h or h == 0 then w, h = 1920, 1080 end
    local width = math.floor(1080 * w / h + 0.5)
    local bar = 84
    local top = (opts.position == "top") and 0 or (1080 - bar)
    local middle = top + bar / 2
    local text_style = "\\bord0\\shad0\\fs44\\1c&HFFFFFF&\\fnDejaVu Sans"

    overlay.res_x, overlay.res_y = width, 1080
    if showing == "clock" then
        -- Right-hand end of the dashboard's 128-pixel header.
        overlay.data = string.format("{\\an6\\pos(%d,64)\\bord0\\shad0\\b1\\fs76\\1c&HFFFFFF&\\fnDejaVu Sans}%s",
            width - 56, ass_escape(time_now()))
        overlay:update()
        return
    end
    overlay.data = table.concat({
        -- dark strip, slightly see-through
        string.format("{\\an7\\pos(0,%d)\\bord0\\shad0\\1c&H000000&\\1a&H40&\\p1}m 0 0 l %d 0 %d %d 0 %d{\\p0}",
            top, width, width, bar, bar),
        string.format("{\\an4\\pos(40,%d)%s}%s", middle, text_style, ass_escape(clock())),
        string.format("{\\an6\\pos(%d,%d)%s}%s", width - 40, middle, text_style, ass_escape(weather())),
    }, "\n")
    overlay:update()
end

-- ---------------------------------------------------------------- decorations

local lights_overlay = mp.create_osd_overlay("ass-events")
local snow_overlay = mp.create_osd_overlay("ass-events")
lights_overlay.z, snow_overlay.z, overlay.z = 1, 2, 3   -- snow over the lights, clock on top
local snow_timer, lights_timer = nil, nil
local flakes = {}
local last_frame = nil

local function wanted(kind)
    local d = opts.decorations
    if d == "auto" then
        local month, day = tonumber(os.date("%m")), tonumber(os.date("%d"))
        if not (month == 12 or (month == 1 and day <= 6)) then return false end
        return true
    end
    return d == "both" or d == kind
end

local function canvas_width()
    local w, h = mp.get_osd_size()
    if not w or not h or h == 0 then w, h = 1920, 1080 end
    return math.floor(1080 * w / h + 0.5)
end

-- A circle of radius r as an ASS drawing, centred on (r, r).
local function circle(r)
    local k, d = r * 0.5523, 2 * r
    return string.format("m %.1f 0 b %.1f 0 %.1f %.1f %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f " ..
        "b %.1f %.1f 0 %.1f 0 %.1f b 0 %.1f %.1f 0 %.1f 0",
        r, r + k, d, r - k, d, r,            -- top to right
        d, r + k, r + k, d, r, d,            -- right to bottom
        r - k, d, r + k, r,                  -- bottom to left
        r - k, r - k, r)                     -- left to top
end

-- Bulb colours (ASS colours are &HBBGGRR&): red, green, gold, blue, warm white.
local BULBS = { "&H3A3AFF&", "&H48D14A&", "&H1ACCFF&", "&HFF8F2A&", "&HC8F2FF&" }
local DIM = { "&H1A1A70&", "&H205E21&", "&H0A5A72&", "&H723F12&", "&H5A6C72&" }
local SPAN, SAG = 150, 16

local function bezier(t, a, b, c, d)
    local u = 1 - t
    return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d
end

local function draw_lights()
    local width = canvas_width()
    local out = {}
    local n = 0
    -- Two strings: along the top of the header, and along its bottom edge (y = 128).
    local f = opts.logo ~= "" and io.open(opts.logo, "r")
    if f then f:close() end
    for _, y in ipairs({ 2, 128 }) do
        local x = (y == 2 and f) and 190 or 0   -- leave the logo clear
        while x < width do
            local x1 = math.min(x + SPAN, width + SPAN)
            local c1x, c2x, cy = x + SPAN * 0.3, x + SPAN * 0.7, y + SAG * 4 / 3
            -- the wire: a thin band along the curve
            out[#out + 1] = string.format(
                "{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H1F3A1F&\\p1}m %d %d b %d %d %d %d %d %d " ..
                "l %d %d b %d %d %d %d %d %d{\\p0}",
                x, y, c1x, cy, c2x, cy, x1, y, x1, y + 3, c2x, cy + 3, c1x, cy + 3, x, y + 3)
            for _, t in ipairs({ 0.2, 0.5, 0.8 }) do
                n = n + 1
                local bx = bezier(t, x, c1x, c2x, x1)
                local by = bezier(t, y, cy, cy, y) + 2
                local colour = (n % #BULBS) + 1
                local on = math.random() < 0.78
                if on then   -- soft glow behind a lit bulb
                    out[#out + 1] = string.format(
                        "{\\an7\\pos(%.1f,%.1f)\\bord0\\shad0\\blur6\\1c%s\\1a&H90&\\p1}%s{\\p0}",
                        bx - 13, by - 7, BULBS[colour], circle(13))
                end
                -- the socket, then the bulb (a slightly long oval)
                out[#out + 1] = string.format(
                    "{\\an7\\pos(%.1f,%.1f)\\bord0\\shad0\\1c&H2A3A2A&\\p1}m 0 0 l 8 0 8 7 0 7{\\p0}",
                    bx - 4, by - 2)
                out[#out + 1] = string.format(
                    "{\\an7\\pos(%.1f,%.1f)\\fscy140\\bord0\\shad0\\1c%s\\p1}%s{\\p0}",
                    bx - 6, by + 4, on and BULBS[colour] or DIM[colour], circle(6))
            end
            x = x1
        end
    end
    lights_overlay.res_x, lights_overlay.res_y = width, 1080
    lights_overlay.data = table.concat(out, "\n")
    lights_overlay:update()
end

local function new_flake(width, anywhere)
    local big = math.random() < 0.22
    return {
        x = math.random() * width,
        y = anywhere and math.random() * 1080 or -30 - math.random() * 200,
        size = big and (24 + math.random() * 20) or (2.5 + math.random() * 4),
        star = big,                          -- a snowflake shape instead of a dot
        speed = 35 + math.random() * 60,     -- pixels a second
        sway = 8 + math.random() * 22,
        freq = 0.3 + math.random() * 0.6,
        phase = math.random() * 6.28,
        alpha = string.format("&H%02X&", 0x30 + math.random(0, 0x60)),
    }
end

local function draw_snow()
    local width = canvas_width()
    local now = mp.get_time()
    local dt = last_frame and math.min(now - last_frame, 0.25) or 0
    last_frame = now
    local count = math.max(0, math.floor(tonumber(opts.snowflakes) or 60))
    while #flakes < count do flakes[#flakes + 1] = new_flake(width, true) end
    while #flakes > count do table.remove(flakes) end
    local out = {}
    for i, f in ipairs(flakes) do
        f.y = f.y + f.speed * dt
        if f.y > 1100 then
            flakes[i] = new_flake(width, false)
            f = flakes[i]
        end
        local x = f.x + math.sin(now * f.freq + f.phase) * f.sway
        if f.star then
            out[#out + 1] = string.format(
                "{\\an5\\pos(%.1f,%.1f)\\frz%.0f\\bord0\\shad0\\fnDejaVu Sans\\fs%.0f\\1c&HFFFFFF&\\1a%s}\226\157\132",
                x, f.y, (now * 20 + f.phase * 40) % 360, f.size, f.alpha)
        else
            out[#out + 1] = string.format(
                "{\\an7\\pos(%.1f,%.1f)\\bord0\\shad0\\1c&HFFFFFF&\\1a%s\\p1}%s{\\p0}",
                x - f.size, f.y - f.size, f.alpha, circle(f.size))
        end
    end
    snow_overlay.res_x, snow_overlay.res_y = width, 1080
    snow_overlay.data = table.concat(out, "\n")
    snow_overlay:update()
end

local function decorations(on)
    if on and wanted("lights") then
        if not lights_timer then
            draw_lights()
            lights_timer = mp.add_periodic_timer(0.7, draw_lights)   -- twinkle
        end
    elseif lights_timer then
        lights_timer:kill(); lights_timer = nil; lights_overlay:remove()
    end
    if on and wanted("snow") then
        if not snow_timer then
            last_frame = nil
            snow_timer = mp.add_periodic_timer(1 / 24, draw_snow)
        end
    elseif snow_timer then
        snow_timer:kill(); snow_timer = nil; snow_overlay:remove()
    end
end

mp.register_event("file-loaded", function()
    local path = mp.get_property("path") or ""
    local ext = (path:match("%.([^./]+)$") or ""):lower()
    if opts.dashboard ~= "" and path == opts.dashboard then
        showing = "clock"
    elseif opts.bar == "yes" and IMAGES[ext] and path:sub(1, #opts.skip_dir) ~= opts.skip_dir then
        showing = "bar"
    else
        showing = false
    end
    decorations(showing == "clock")
    draw()
end)
mp.observe_property("osd-dimensions", "native", function() draw() end)
mp.add_periodic_timer(5, function()   -- keeps the clock and weather current
    draw()
    decorations(showing == "clock")      -- (and starts/stops them on 1 Dec / 7 Jan)
end)
