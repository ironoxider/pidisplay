-- AV Display info bar for mpv: date, time and weather in a strip along the bottom (or top)
-- of the screen, on photos only. Hidden on videos and on web-page slides.
-- On the dashboard slide it draws a live clock in the dashboard's header instead.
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
    draw()
end)
mp.observe_property("osd-dimensions", "native", function() draw() end)
mp.add_periodic_timer(5, draw)   -- keeps the clock and weather current
