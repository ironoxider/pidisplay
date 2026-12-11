-- AV Display info bar for mpv: date, time and weather in a strip along the bottom (or top)
-- of the screen, on photos only. Hidden on videos and on web-page slides.
-- On the dashboard slide it draws a live clock in the dashboard's header instead, and the
-- seasonal decorations: strings of twinkling lights along the header and falling snow.
-- Lists too long for their card scroll slowly: dashboard.py cuts a strip for each, and they
-- are slid through the card's window with mpv's overlay-add (a bitmap overlay, drawn above
-- everything else, so the snow falls behind the cards while that happens).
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
    snowflakes = 60,      -- how many (fewer = less work for a Pi 3)
    logo = "",            -- the dashboard's logo: the top string of lights starts after it
    strips = "",          -- dashboard.py's strips.json: the lists that scroll
    screen_file = "",     -- where to write the screen's size, so the dashboard is drawn to fit
    scroll_speed = 40,    -- pixels a second (at 1080 lines)
    scroll_pause = 4,     -- seconds at the top of the list each time round
}
require("mp.options").read_options(opts, "avdisplay")
local utils = require("mp.utils")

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

local card_clip = ""   -- "\\iclip(...)": the cards, while lists scroll (snow falls behind them)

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
                "{\\an5\\pos(%.1f,%.1f)\\frz%.0f\\bord0\\shad0\\fnDejaVu Sans\\fs%.0f\\1c&HFFFFFF&\\1a%s%s}\226\157\132",
                x, f.y, (now * 20 + f.phase * 40) % 360, f.size, f.alpha, card_clip)
        else
            out[#out + 1] = string.format(
                "{\\an7\\pos(%.1f,%.1f)\\bord0\\shad0\\1c&HFFFFFF&\\1a%s%s\\p1}%s{\\p0}",
                x - f.size, f.y - f.size, f.alpha, card_clip, circle(f.size))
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


-- ---------------------------------------------------------------- scrolling lists

local strips = nil        -- strips.json, when it belongs to the picture on screen
local strips_mtime = nil  -- when strips.json was last read
local shown_mtime = nil   -- the dashboard picture's time stamp when it was loaded
local scroll_timer = nil
local scroll_last = nil
local scroll_state = {}   -- strip file -> seconds scrolled so far (kept across reloads)
local overlays_on = false

local function placement()
    -- Where mpv put the picture: its margins, and how much it was scaled.
    local d = mp.get_property_native("osd-dimensions")
    if not d or not strips or not d.w or d.w == 0 then return nil end
    local shown_w = d.w - (d.ml or 0) - (d.mr or 0)
    return d.ml or 0, d.mt or 0, shown_w / strips.size[1], d
end

local function scroll_stop()
    if scroll_timer then scroll_timer:kill(); scroll_timer = nil end
    if overlays_on then
        for i = 1, 29 do mp.commandv("overlay-remove", tostring(i)) end
        overlays_on = false
    end
    card_clip = ""
end

local function scroll_frame()
    local now = mp.get_time()
    local dt = scroll_last and math.min(now - scroll_last, 0.25) or 0
    scroll_last = now
    local ml, mt, k = placement()
    if not ml or math.abs(k - 1) > 0.01 then   -- drawn for another screen size: wait for a new one
        scroll_stop()
        return
    end
    overlays_on = true
    local scale = strips.scale or 1
    local speed = (tonumber(opts.scroll_speed) or 40) * scale
    local pause = tonumber(opts.scroll_pause) or 4
    for i, st in ipairs(strips.strips) do
        local t = (scroll_state[st.file] or 0) + dt
        local cycle = pause + st.loop / speed
        t = t % cycle
        scroll_state[st.file] = t
        local row = math.floor(math.max(0, t - pause) * speed) % st.loop
        mp.commandv("overlay-add", tostring(i), tostring(math.floor(ml + st.x + 0.5)),
            tostring(math.floor(mt + st.y + 0.5)), st.file, tostring(row * st.stride), "bgra",
            tostring(st.w), tostring(st.h), tostring(st.stride))
        if st.fade_h and st.fade_h > 0 then   -- soft top and bottom edges, over the list
            local x = tostring(math.floor(ml + st.x + 0.5))
            mp.commandv("overlay-add", tostring(10 + i), x, tostring(math.floor(mt + st.y + 0.5)),
                st.fade_top, "0", "bgra", tostring(st.w), tostring(st.fade_h), tostring(st.stride))
            mp.commandv("overlay-add", tostring(20 + i), x,
                tostring(math.floor(mt + st.y + st.h - st.fade_h + 0.5)),
                st.fade_bottom, "0", "bgra", tostring(st.w), tostring(st.fade_h), tostring(st.stride))
        end
    end
end

local function read_strips()
    if opts.strips == "" then return nil end
    local f = io.open(opts.strips, "r")
    if not f then return nil end
    local data = utils.parse_json(f:read("*a") or "")
    f:close()
    if not data or type(data.strips) ~= "table" or type(data.size) ~= "table" then return nil end
    return data
end

local function scroll_update()
    -- (Re)start scrolling if the picture on screen has strips; called when it is loaded and
    -- every few seconds (the strips may be newer than the picture until mpv reloads it).
    if showing ~= "clock" then strips = nil; scroll_stop(); return end
    local info = utils.file_info(opts.strips)
    local mtime = info and info.mtime or nil
    if mtime ~= strips_mtime then
        strips_mtime = mtime
        strips = mtime and read_strips() or nil
        local keep = {}   -- forget lists that are gone
        for _, st in ipairs(strips and strips.strips or {}) do keep[st.file] = scroll_state[st.file] end
        scroll_state = keep
    end
    local ok = strips and shown_mtime and strips.png_mtime == shown_mtime
    if not ok then scroll_stop(); return end
    -- Snow falls behind the cards (it couldn't be seen over the scrolling lists anyway).
    local ml, mt, k, d = placement()
    local clip = {}
    if ml and d.h and d.h > 0 then
        local c = 1080 / d.h   -- screen pixels -> the snow's 1080-line canvas
        for _, r in ipairs(strips.cards or {}) do
            local x1, y1 = (ml + r[1] * k) * c, (mt + r[2] * k) * c
            local x2, y2 = x1 + r[3] * k * c, y1 + r[4] * k * c
            clip[#clip + 1] = string.format("m %d %d l %d %d %d %d %d %d", x1, y1, x2, y1, x2, y2, x1, y2)
        end
    end
    card_clip = (#clip > 0 and #strips.strips > 0) and ("\\iclip(" .. table.concat(clip, " ") .. ")") or ""
    if #strips.strips == 0 then scroll_stop(); return end
    if not scroll_timer then
        scroll_last = nil
        scroll_timer = mp.add_periodic_timer(1 / 30, scroll_frame)
    end
end

local function report_screen()
    if opts.screen_file == "" then return end
    local w, h = mp.get_osd_size()
    if not w or not h or w == 0 or h == 0 then return end
    local line = string.format("%d %d\n", w, h)
    local f = io.open(opts.screen_file, "r")
    local old = f and f:read("*a")
    if f then f:close() end
    if old == line then return end
    f = io.open(opts.screen_file, "w")
    if f then f:write(line); f:close() end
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
    if showing == "clock" then
        local info = utils.file_info(path)
        shown_mtime = info and info.mtime or nil
    end
    decorations(showing == "clock")
    scroll_update()
    draw()
end)
mp.observe_property("osd-dimensions", "native", function()
    report_screen()
    draw()
    scroll_update()
end)
mp.add_periodic_timer(5, function()   -- keeps the clock and weather current
    draw()
    decorations(showing == "clock")      -- (and starts/stops them on 1 Dec / 7 Jan)
    scroll_update()
end)
