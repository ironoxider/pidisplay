#!/bin/bash
# AV Display: endless full-screen slideshow of photos and videos from a folder.
# Made for Raspberry Pi running Raspberry Pi OS Lite, no desktop. Two ways of playing:
#
#   Pi 1/2/3 on the older OS (Buster), where omxplayer is installed:
#       videos -> omxplayer (the Pi's hardware video decoder, needed on a B+)
#       photos -> fbi (draws straight to the screen)
#   Pi 3 B+, 4, 5 on the current OS (no omxplayer):
#       photos and videos -> one mpv playing the whole list, so it goes from one to the
#       next without the console showing in between
#
# PLAYER=auto (the default) picks by what is installed; PLAYER=mpv or PLAYER=omxplayer forces one.
#
# Settings come from /etc/av-display.conf (see av-display.conf). The folder is re-read every
# time round, so files you add or delete show up on the next pass without restarting.
#
# What is shown, first match wins: a plugged-in USB stick, then the local copy of the network
# folder (NETWORK_SHARE), then MEDIA_DIR.
#
# mpv mode only (Pi 3 B+, 4, 5 on the current OS):
#   - INFO_BAR: date, time and weather along the bottom of photos (infobar.lua, weather.py)
#   - DASHBOARD: a "Today" slide (dashboard.py) with the current period, music lessons, clubs,
#     sports, events and the weather, from Google Sheets. Between periods it is the only slide.
#   - web pages as slides: a .url file in the folder (e.g. a link dragged out of a browser).
#     Chromium takes a picture of the page every PAGE_MINUTES and it is shown like a photo.
#
#   sudo av-display --sync      copy the network folder now and show what happened (for testing)
#   sudo av-display --weather   get the weather now and show it (for testing)
#   sudo av-display --dashboard read the schedule sheets now and show what was found
#   sudo av-display --web-password   set the password for the settings page (web.py)

CONF=/etc/av-display.conf
MEDIA_DIR=/home/pi/media
IMAGE_SECONDS=10
SHUFFLE=no
AUDIO=hdmi
USE_USB=yes
USB_FOLDER=slideshow
USB_DASHBOARD=no
PDF_MAX_PAGES=20
NETWORK_SHARE=
NETWORK_USER=
NETWORK_PASSWORD=
NETWORK_DOMAIN=
NETWORK_OPTIONS=
NETWORK_SYNC_MINUTES=2
DRIVE_FOLDER=             # a Google Drive folder's link: its slides, docs, photos, videos are shown
DRIVE_SYNC_MINUTES=2
PLAYER=auto
MPV_OPTIONS=
INFO_BAR=yes
INFO_BAR_POSITION=bottom
CLOCK_24H=no
WEATHER_ZIP=
WEATHER_LAT=
WEATHER_LON=
WEATHER_UNITS=F
WEATHER_MINUTES=15
PAGE_MINUTES=5
PAGE_ZOOM=1
DASHBOARD=no
DASHBOARD_TITLE=
DASHBOARD_LOGO=/var/lib/av-display/logo.png   # uploaded on the settings page
DASHBOARD_DECORATIONS=auto
DASHBOARD_BREAK_FIREWORKS=yes
DASHBOARD_SEASONS=yes
DASHBOARD_AUTO_THEMES=winter,valentine,stpatrick,piday,spring,aprilfools,july4,constitution,autumn,events,breaks
DASHBOARD_THEME_DATES=   # the school's own dates, e.g. "12/17=history"
DASHBOARD_HOLIDAY_COLOURS=yes
DASHBOARD_DUCKS=yes
DASHBOARD_PEEK=yes
DASHBOARD_PEEK_PICTURE=/var/lib/av-display/peek-picture   # uploaded on the settings page
DASHBOARD_PEEK_CAPTION="Surprise!"
DASHBOARD_PEEK_MINUTES=5
DASHBOARD_EVENT_THEMES="history day=history, constitution day=history, science fair=science, pi day=piday"
DASHBOARD_THEME=hudson
DASHBOARD_BACKGROUND=
DASHBOARD_HEADER=
DASHBOARD_CARDS=
DASHBOARD_TEXT=
DASHBOARD_HIGHLIGHT=
DASHBOARD_SHEETS=
DASHBOARD_CALENDARS=
GOOGLE_KEY_FILE=/etc/av-display-google.json
DASHBOARD_EVERY=4
DASHBOARD_BETWEEN_PERIODS=yes
DASHBOARD_BETWEEN_TITLE="Head to class"
DASHBOARD_BETWEEN_COLOUR=
DASHBOARD_COUNTDOWN=yes
DASHBOARD_HURRY_SECONDS=60
DASHBOARD_NAMES=initial
DASHBOARD_FETCH_MINUTES=5
DASHBOARD_SCROLL=yes
DASHBOARD_UPCOMING_DAYS=7
DASHBOARD_EMPTY_SLIDE=lessons
DASHBOARD_EMPTY_PICK=rotate
DASHBOARD_EMPTY_PICTURE=/var/lib/av-display/empty-picture   # uploaded on the settings page
THISDAY=no
THISDAY_WIKIPEDIA=yes
THISDAY_APRIL_FOOLS=yes
[ -f "$CONF" ] && . "$CONF"

TTY=${AV_TTY:-/dev/tty1}
USB_MOUNT=/mnt/av-display-usb
IMAGE_EXT="jpg jpeg png gif bmp"
VIDEO_EXT="mp4 m4v mov mkv avi h264 mpg mpeg webm"
PAGE_EXT="url"
CONVERT_EXT="pdf heic heif webp"   # turned into pictures first (convert_slides): PDF pages, iPhone photos
LIB=${AV_LIB:-/usr/local/lib/av-display}
STATE_DIR=/var/lib/av-display
RUN_DIR=/run/av-display
WEATHER_FILE=$RUN_DIR/weather.txt
PAGES_DIR=$STATE_DIR/pages
CONVERT_DIR=$STATE_DIR/converted   # pictures made from PDFs and iPhone photos (kept 3 days unused)
UPLOAD_DIR=$STATE_DIR/uploads   # added on the settings page (web.py); shown with the rest
DASH_DIR=$STATE_DIR/dashboard
DASH_HTML=$RUN_DIR/dashboard.html
DASH_PNG=$DASH_DIR/dashboard.png
DASH_MODE=$RUN_DIR/dashboard-mode
DASH_STRIPS=$RUN_DIR/strips/strips.json   # long lists that scroll (in RAM): where they are
DASH_OCCASION=$RUN_DIR/dashboard-occasion   # "break" on the last day before a break
DASH_PEEK=$RUN_DIR/peek   # April Fools': the pop-in picture, ready for infobar.lua
DASH_COUNTDOWN=$RUN_DIR/dashboard-countdown   # between classes: when the next bell rings
DASH_SLIDES=$RUN_DIR/slides.list   # the slideshow's photos: one fills an empty lessons box
THISDAY_HTML=$RUN_DIR/thisday.html
THISDAY_PNG=$DASH_DIR/thisday.png   # "This Day in History" (thisday.py), made once a day
SCREEN_FILE=$RUN_DIR/screen-size    # the screen's size in pixels, written by infobar.lua
PAGE_USER=${AV_PAGE_USER-avdisplay}   # Chromium runs as this user, never as root
declare -A WARNED=()
NET_MOUNT=/mnt/av-display-share
NET_COPY=/var/lib/av-display/network
DRIVE_COPY=/var/lib/av-display/drive   # the copy of the Google Drive folder (drive.py)
FBI_PID=
MPV_PID=
WEATHER_PID=
DASH_PID=
THISDAY_PID=
SYNC_PID=
PLAYLIST=/run/av-display.m3u

log() { echo "av-display: $*" >&2; }

has_ext() {   # has_ext FILE "ext list"
    local ext="${1##*.}"; ext="${ext,,}"
    [[ " $2 " == *" $ext "* ]]
}

screen_setup() {
    # No cursor, no screen blanking, and black text on black, so the console never shows
    # any writing in the moments between photos and videos.
    setterm --foreground black --background black --cursor off --blank 0 --powersave off \
        >"$TTY" 2>/dev/null
    clear >"$TTY" 2>/dev/null
    dmesg --console-off 2>/dev/null
}

stop_image() {
    if [ -n "$FBI_PID" ]; then
        kill "$FBI_PID" 2>/dev/null
        wait "$FBI_PID" 2>/dev/null
        FBI_PID=
    fi
    pkill -x fbi 2>/dev/null
}

start_fbi() {   # start_fbi [fbi options] FILES...   (runs in the background, sets FBI_PID)
    # One fbi shows a whole run of photos with its own timer (-t), so there is no gap
    # between them: it keeps the old photo up while it opens the next one.
    # -T 1: first console  -a: fit to screen  --noverbose: no file name bar
    # fbi must read from the screen's console: with no input (</dev/null) it treats that
    # as "quit" and closes at once.
    fbi -T 1 -a --noverbose --nocomments -t "$IMAGE_SECONDS" "$@" <"$TTY" >/dev/null 2>&1 &
    FBI_PID=$!
}

show_images() {   # show_images FILES...   shows each once, returns after the last one
    start_fbi --once "$@"
    local started=$SECONDS
    wait "$FBI_PID" 2>/dev/null
    FBI_PID=
    if [ $(( SECONDS - started )) -lt 2 ]; then
        log "fbi closed right after opening $1 (unreadable photo, or no access to $TTY)"
        sleep 2
    fi
}

play_video() {
    stop_image
    if command -v omxplayer >/dev/null; then
        # -b: black background  --no-osd/--no-keys: nothing on screen, ignore the keyboard
        omxplayer -b --no-osd --no-keys --aspect-mode letterbox -o "$AUDIO" "$1" \
            </dev/null >/dev/null 2>&1
    else
        log "omxplayer is not installed; skipping $1 (set PLAYER=auto or PLAYER=mpv)"
        sleep 1
    fi
    screen_setup
}

use_mpv() {
    case "$PLAYER" in
        mpv) return 0 ;;
        omxplayer) return 1 ;;
        *) ! command -v omxplayer >/dev/null && command -v mpv >/dev/null ;;
    esac
}

stop_mpv() {
    if [ -n "$MPV_PID" ]; then
        kill "$MPV_PID" 2>/dev/null
        wait "$MPV_PID" 2>/dev/null
        MPV_PID=
    fi
    pkill -x mpv 2>/dev/null
}

start_mpv() {   # start_mpv FILES...   loops the list until stopped (sets MPV_PID)
    printf '%s\n' "$@" >"$PLAYLIST"
    local extra=() shuffle=()
    [ -n "$MPV_OPTIONS" ] && read -ra extra <<<"$MPV_OPTIONS"
    [ "$SHUFFLE" = yes ] && shuffle=(--shuffle)
    local seconds=$IMAGE_SECONDS
    # A single photo just stays up, instead of being reloaded every IMAGE_SECONDS.
    [ $# -eq 1 ] && ! has_ext "$1" "$VIDEO_EXT" && seconds=inf
    # The dashboard on its own is reloaded every 30 s, so changes to it show up.
    [ $# -eq 1 ] && [ "$1" = "$DASH_PNG" ] && seconds=30
    local bar=()
    if { [ "$INFO_BAR" = yes ] || [ "$DASHBOARD" = yes ] || [ "$THISDAY" = yes ]; } && [ -f "$LIB/infobar.lua" ]; then
        bar=(--script="$LIB/infobar.lua"
             --script-opts="avdisplay-weather_file=$WEATHER_FILE,avdisplay-skip_dir=$PAGES_DIR/,avdisplay-position=$INFO_BAR_POSITION,avdisplay-clock24=$CLOCK_24H,avdisplay-bar=$INFO_BAR,avdisplay-dashboard=$DASH_PNG,avdisplay-thisday=$THISDAY_PNG,avdisplay-decorations=$DASHBOARD_DECORATIONS,avdisplay-occasion_file=$DASH_OCCASION,avdisplay-break_fireworks=$DASHBOARD_BREAK_FIREWORKS,avdisplay-seasons=$DASHBOARD_SEASONS,avdisplay-auto_themes=${DASHBOARD_AUTO_THEMES//,/ },avdisplay-logo=$DASHBOARD_LOGO,avdisplay-strips=$DASH_STRIPS,avdisplay-countdown_file=$DASH_COUNTDOWN,avdisplay-ducks=$DASHBOARD_DUCKS,avdisplay-peek=$DASHBOARD_PEEK,avdisplay-peek_file=$DASH_PEEK/peek.json,avdisplay-peek_minutes=$DASHBOARD_PEEK_MINUTES,avdisplay-screen_file=$SCREEN_FILE")
    fi
    # Straight to the screen through the GPU (no desktop), hardware decoding where the Pi has
    # it (H.265/HEVC on a Pi 5), photos shown IMAGE_SECONDS each, nothing drawn on top, and
    # the keyboard ignored. MPV_OPTIONS come last, so they can change any of these.
    # A Pi 2/3 has an H.264 decoder that mpv only uses when asked (through V4L2).
    local hwdec=auto
    case "$(tr -d '\0' </proc/device-tree/model 2>/dev/null)" in
        *"Pi 2"*|*"Pi 3"*|*"Zero 2"*) hwdec=v4l2m2m-copy,auto ;;
    esac
    mpv --vo=gpu --gpu-context=drm --hwdec="$hwdec" --fs \
        --image-display-duration="$seconds" --loop-playlist=inf "${shuffle[@]}" \
        --osd-level=0 --no-osc --no-input-default-bindings --no-input-terminal \
        --cursor-autohide=always --msg-level=all=error "${bar[@]}" \
        "${extra[@]}" --playlist="$PLAYLIST" </dev/null >/dev/null &
    MPV_PID=$!
}

page_url() {   # the web address in a .url file: "URL=https://..." (Windows shortcut) or a bare line
    tr -d '\r' <"$1" 2>/dev/null |
        sed -n -E 's/^[[:space:]]*URL[[:space:]]*=[[:space:]]*//p; s/^[[:space:]]*(https?:\/\/)/\1/p' |
        grep -m1 -E '^https?://[^[:space:]]+$'
}

page_snapshot() {   # page_snapshot URLFILE URL -> where its picture is kept
    echo "$PAGES_DIR/$(printf '%s\n%s' "$1" "$2" | md5sum | cut -c1-16).png"
}

browser() {   # browser NAME CHROMIUM-ARGS...   run headless Chromium (as PAGE_USER, never root)
    # NAME keeps the dashboard's Chromium apart from the web pages' (they can run at once).
    local name=$1 browser runas=() sandbox=()
    shift
    browser=${AV_BROWSER:-$(command -v chromium || command -v chromium-browser)}
    if [ -z "$browser" ]; then
        log "web pages need Chromium; run the installer again (sudo ./install.sh)"
        return 1
    fi
    if [ -n "$PAGE_USER" ]; then
        if ! id "$PAGE_USER" >/dev/null 2>&1; then
            log "user $PAGE_USER is missing; run the installer again (sudo ./install.sh)"
            return 1
        fi
        # Its own home (the pages folder), since it can't write to root's.
        runas=(runuser -u "$PAGE_USER" -- env HOME="$PAGES_DIR" XDG_CACHE_HOME="$PAGES_DIR/.cache"
               XDG_CONFIG_HOME="$PAGES_DIR/.config")
    elif [ "$(id -u)" -eq 0 ]; then
        sandbox=(--no-sandbox)   # testing only: Chromium won't run as root otherwise
    fi
    # --virtual-time-budget: let the page finish loading (up to 15 s) first.
    nice -n 10 timeout 90 "${runas[@]}" "$browser" --headless=new "${sandbox[@]}" \
        --no-first-run --disable-gpu --hide-scrollbars --mute-audio \
        --user-data-dir="$PAGES_DIR/.profile-$name" --virtual-time-budget=15000 "$@" 2>/dev/null
}

render_page() {   # render_page URL OUT.png [ZOOM] [NAME]   (a picture of the page, by Chromium)
    local zoom=${3:-$PAGE_ZOOM} name=${4:-page}
    local tmp="$PAGES_DIR/.render-$name.png" w h
    # A smaller window at a larger zoom gives the same 1920x1080 picture with bigger text.
    w=$(awk -v z="$zoom" 'BEGIN { printf "%d", 1920 / z }')
    h=$(awk -v z="$zoom" 'BEGIN { printf "%d", 1080 / z }')
    rm -f "$tmp"
    browser "$name" --window-size="$w,$h" --force-device-scale-factor="$zoom" \
        --screenshot="$tmp" "$1" >/dev/null
    if [ -s "$tmp" ]; then
        mv -f "$tmp" "$2"   # same name every time: mpv shows the new picture next time round
    else
        rm -f "$tmp"
        log "could not load the web page $1"
        return 1
    fi
}

screen_scale() {   # how much bigger than 1920x1080 the screen is (from infobar.lua), e.g. 2 for 4K
    local w h
    read -r w h 2>/dev/null <"$SCREEN_FILE"
    if [[ "$w" =~ ^[0-9]+$ && "$h" =~ ^[0-9]+$ ]] && [ "$w" -gt 0 ] && [ "$h" -gt 0 ]; then
        awk -v w="$w" -v h="$h" 'BEGIN { s = w / 1920; if (h / 1080 < s) s = h / 1080
                                         if (s < 0.5) s = 0.5; if (s > 2) s = 2; printf "%.3f", s }'
    else
        echo 1.000
    fi
}

render_dashboard() {   # the dashboard page -> DASH_PNG (+ the strips of lists that scroll)
    local scale tmp="$PAGES_DIR/.render-dashboard.png" layout="$RUN_DIR/dashboard-layout.json" total
    if [ "$DASH_SCROLL" != yes ]; then
        rm -f "$DASH_STRIPS"
        render_page "file://$DASH_HTML" "$DASH_PNG" 1 dashboard
        return
    fi
    scale=$(screen_scale)
    # 1: lay the page out, to learn how tall it is with the long lists' strips below it;
    browser dashboard --window-size=1920,1080 --dump-dom "file://$DASH_HTML" >"$RUN_DIR/dashboard-dom.html"
    total=$(python3 -I "$LIB/dashboard.py" layout --dom "$RUN_DIR/dashboard-dom.html" --out "$layout") || total=1080
    # 2: a picture of all of it, at the screen's own resolution (sharp on a 4K screen too);
    rm -f "$tmp"
    browser dashboard --window-size="1920,$total" --force-device-scale-factor="$scale" \
        --screenshot="$tmp" "file://$DASH_HTML" >/dev/null
    # 3: cut into the screen picture and the strips.
    if [ -s "$tmp" ] && python3 -I "$LIB/dashboard.py" cut --shot "$tmp" --layout "$layout" \
            --scale "$scale" --out "$DASH_PNG" --manifest "$DASH_STRIPS"; then
        DASH_SCALE=$scale
    else
        log "could not make the dashboard picture"
    fi
    rm -f "$tmp"
}

refresh_pages() {   # refresh_pages FILES...   re-take old or missing page pictures
    local f url png
    for f in "$@"; do
        has_ext "$f" "$PAGE_EXT" || continue
        url=$(page_url "$f")
        if [ -z "$url" ]; then
            [ -z "${WARNED[$f]}" ] && log "no web address (http:// or https://) in $f"
            WARNED[$f]=1
            continue
        fi
        png=$(page_snapshot "$f" "$url")
        if [ ! -s "$png" ] || [ "$f" -nt "$png" ] || [ -n "$(find "$png" -mmin +"$PAGE_MINUTES" 2>/dev/null)" ]; then
            render_page "$url" "$png"
        fi
    done
    # Pictures of pages that were removed stop being refreshed; clear them out after a day.
    find "$PAGES_DIR" -maxdepth 1 -name '*.png' -mmin +1440 -delete 2>/dev/null
}

update_weather() {
    python3 -I "$LIB/weather.py" --zip "$WEATHER_ZIP" --lat "$WEATHER_LAT" --lon "$WEATHER_LON" \
        --units "$WEATHER_UNITS" --out "$WEATHER_FILE" --json-out "$RUN_DIR/weather.json" \
        --cache "$STATE_DIR/weather-location.json"
}

weather_loop() {
    while true; do
        if update_weather >/dev/null; then
            sleep $(( WEATHER_MINUTES * 60 ))
        else
            sleep 300   # try again sooner after a failure
        fi
    done
}

dashboard_args() {   # the settings dashboard.py needs, as arguments
    local src
    # April Fools' Day: the ducks, the pop-in picture, or both (neither = the usual decorations)
    APRIL_FOOLS=no
    { [ "$DASHBOARD_DUCKS" = yes ] || [ "$DASHBOARD_PEEK" = yes ]; } && APRIL_FOOLS=yes
    PEEK_PICTURE=
    [ "$DASHBOARD_PEEK" = yes ] && PEEK_PICTURE=$DASHBOARD_PEEK_PICTURE
    DASH_ARGS=(--key "$GOOGLE_KEY_FILE" --cache "$STATE_DIR/dashboard-cache.json"
               --fetch-minutes "$DASHBOARD_FETCH_MINUTES" --weather "$RUN_DIR/weather.json"
               --title "$DASHBOARD_TITLE" --logo "$DASHBOARD_LOGO" --names "$DASHBOARD_NAMES"
               --theme "$DASHBOARD_THEME" --background "$DASHBOARD_BACKGROUND"
               --header "$DASHBOARD_HEADER" --cards "$DASHBOARD_CARDS" --text "$DASHBOARD_TEXT"
               --highlight "$DASHBOARD_HIGHLIGHT"
               --between-periods "$DASHBOARD_BETWEEN_PERIODS" --between-title "$DASHBOARD_BETWEEN_TITLE"
               --between-colour "$DASHBOARD_BETWEEN_COLOUR"
               --countdown "${DASHBOARD_COUNTDOWN:-yes}" --hurry-seconds "${DASHBOARD_HURRY_SECONDS:-60}"
               --decorations "$DASHBOARD_DECORATIONS" --break-fireworks "$DASHBOARD_BREAK_FIREWORKS"
               --seasons "$DASHBOARD_SEASONS" --holiday-colours "$DASHBOARD_HOLIDAY_COLOURS"
               --event-themes "$DASHBOARD_EVENT_THEMES" --april-fools "$APRIL_FOOLS"
               --auto-themes "$DASHBOARD_AUTO_THEMES" --theme-dates "$DASHBOARD_THEME_DATES"
               --upcoming-days "${DASHBOARD_UPCOMING_DAYS:-7}" --thumbs "$RUN_DIR/slide-thumbs")
    # A photo in an empty lessons (and/or events) box: the slideshow's, or one fixed picture.
    [ "${DASHBOARD_EMPTY_SLIDE:-no}" != no ] &&
        DASH_ARGS+=(--slides "$DASH_SLIDES" --empty-boxes "$DASHBOARD_EMPTY_SLIDE"
                    --empty-pick "${DASHBOARD_EMPTY_PICK:-rotate}" --empty-picture "$DASHBOARD_EMPTY_PICTURE")
    # Long lists scroll (needs Pillow, to cut the picture up); otherwise they end in "+ N more".
    DASH_SCROLL=no
    [ "$DASHBOARD_SCROLL" = yes ] && python3 -I -c 'import PIL' 2>/dev/null && DASH_SCROLL=yes
    for src in $DASHBOARD_SHEETS; do DASH_ARGS+=(--source "$src"); done
    for src in $DASHBOARD_CALENDARS; do DASH_ARGS+=(--source "calendar:$src"); done
    [ -n "$AV_NOW" ] && DASH_ARGS+=(--now "$AV_NOW")   # testing: pretend it is this time
}

dashboard_loop() {
    # Every 20 s: rebuild the page (it changes when a period starts, the sheets or the weather
    # change), and take a new picture of it only when it changed.
    local out
    dashboard_args
    mkdir -p "$DASH_DIR" "${DASH_STRIPS%/*}"
    while true; do
        out=$(python3 -I "$LIB/dashboard.py" build "${DASH_ARGS[@]}" --scroll "$DASH_SCROLL" \
              --out "$DASH_HTML" --mode-file "$DASH_MODE" --occasion-file "$DASH_OCCASION" \
              --countdown-file "$DASH_COUNTDOWN" --peek-picture "$PEEK_PICTURE" \
              --peek-caption "$DASHBOARD_PEEK_CAPTION" --peek-dir "$DASH_PEEK" --screen-scale "$(screen_scale)")
        # Again when the page changed, or the screen turned out to be a different size.
        if [ "$out" = changed ] || [ ! -s "$DASH_PNG" ] ||
           { [ "$DASH_SCROLL" = yes ] && [ "$(screen_scale)" != "$DASH_SCALE" ]; }; then
            render_dashboard
        fi
        sleep 20
    done
}

thisday_args() {   # the settings thisday.py needs, as arguments
    THISDAY_ARGS=(--cache "$STATE_DIR/thisday" --wikipedia "$THISDAY_WIKIPEDIA"
                  --april-fools "${THISDAY_APRIL_FOOLS:-yes}"
                  --logo "$DASHBOARD_LOGO" --theme "$DASHBOARD_THEME" --background "$DASHBOARD_BACKGROUND"
                  --header "$DASHBOARD_HEADER" --cards "$DASHBOARD_CARDS" --text "$DASHBOARD_TEXT"
                  --highlight "$DASHBOARD_HIGHLIGHT" --holiday-colours "$DASHBOARD_HOLIDAY_COLOURS")
    [ "$DASHBOARD" = yes ] && THISDAY_ARGS+=(--occasion-file "$DASH_OCCASION")
}

thisday_loop() {
    # The "This Day in History" picture: made again when the date or the dashboard's
    # decorations change (checked every 5 minutes), or when the school's list is edited.
    local key last=
    thisday_args
    mkdir -p "$DASH_DIR"
    while true; do
        key="$(date +%F) $(cat "$DASH_OCCASION" 2>/dev/null) $(stat -c %Y "$LIB/thisday.csv" 2>/dev/null)"
        if [ "$key" != "$last" ] || [ ! -s "$THISDAY_PNG" ]; then
            if python3 -I "$LIB/thisday.py" build "${THISDAY_ARGS[@]}" --out "$THISDAY_HTML" &&
               render_page "file://$THISDAY_HTML" "$THISDAY_PNG" 1 thisday; then
                last=$key
            fi
        fi
        sleep 300
    done
}

with_thisday() {   # with_thisday ITEMS...   -> ITEMS with the history slide halfway (sets ITEMS)
    ITEMS=("$@")
    [ "$THISDAY" = yes ] && [ -s "$THISDAY_PNG" ] && [ $# -gt 0 ] || return 0
    [ "$(cat "$DASH_MODE" 2>/dev/null)" = exclusive ] && [ "$DASHBOARD" = yes ] && return 0
    local half=$(( ($# + 1) / 2 )) every=$(( DASHBOARD_EVERY > 0 ? DASHBOARD_EVERY : 4 ))
    # (not straight after a dashboard)
    [ "$DASHBOARD" = yes ] && (( half % every == 0 && half < $# )) && half=$(( half + 1 ))
    ITEMS=("${@:1:half}" "$THISDAY_PNG" "${@:half+1}")
}

with_dashboard() {   # with_dashboard ITEMS...   -> ITEMS with the dashboard put in (sets ITEMS)
    ITEMS=("$@")
    [ "$DASHBOARD" = yes ] && [ -s "$DASH_PNG" ] || return 0
    if [ "$(cat "$DASH_MODE" 2>/dev/null)" = exclusive ] || [ $# -eq 0 ]; then
        ITEMS=("$DASH_PNG")   # between periods (or nothing else to show): only the dashboard
        return 0
    fi
    # First, then again after every DASHBOARD_EVERY slides.
    local i every=$(( DASHBOARD_EVERY > 0 ? DASHBOARD_EVERY : 4 ))
    ITEMS=("$DASH_PNG")
    for (( i=0; i<$#; i++ )); do
        ITEMS+=("${@:i+1:1}")
        if (( (i + 1) % every == 0 && i + 1 < $# )); then ITEMS+=("$DASH_PNG"); fi
    done
}

run_mpv() {
    local folder files list running_list= items f url png stick_only
    mkdir -p "$PAGES_DIR" "$RUN_DIR"
    [ -n "$PAGE_USER" ] && chown "$PAGE_USER" "$PAGES_DIR" 2>/dev/null
    if { [ "$INFO_BAR" = yes ] || [ "$DASHBOARD" = yes ]; } && { [ -n "$WEATHER_ZIP" ] || [ -n "$WEATHER_LAT" ]; }; then
        weather_loop &
        WEATHER_PID=$!
    fi
    if [ "$DASHBOARD" = yes ]; then
        dashboard_loop &
        DASH_PID=$!
    fi
    if [ "$THISDAY" = yes ]; then
        thisday_loop &
        THISDAY_PID=$!
    fi
    local pause=30
    [ "$DASHBOARD" = yes ] && pause=10   # notice quickly when a class ends
    while true; do
        folder=$(pick_folder)
        mapfile -t files < <(media_for "$folder")
        # A plugged-in stick is shown on its own (no dashboard or history slide), unless
        # USB_DASHBOARD=yes.
        stick_only=no
        [ "${folder#"$USB_MOUNT"}" != "$folder" ] && [ "$USB_DASHBOARD" != yes ] && stick_only=yes
        if [ "$DASHBOARD" = yes ] && [ "$stick_only" = no ]; then   # the photos, for the dashboard's empty lessons box
            for f in "${files[@]}"; do
                has_ext "$f" "$IMAGE_EXT" && printf '%s\n' "$f"
                has_ext "$f" "heic heif webp" && expand_media "$f"   # (not PDF pages)
            done \
                >"$DASH_SLIDES.tmp" && mv -f "$DASH_SLIDES.tmp" "$DASH_SLIDES"
        fi
        if [ ${#files[@]} -eq 0 ] && { [ "$DASHBOARD" != yes ] || [ ! -s "$DASH_PNG" ]; }; then
            stop_mpv; running_list=
            if [ "$DASHBOARD" = yes ]; then
                sleep 5   # the dashboard's first picture is on its way
            else
                log "no photos, videos or web pages in $folder; checking again in 30 seconds"
                sleep 30
            fi
            continue
        fi
        # Web pages are shown as their latest picture (once there is one).
        items=()
        for f in "${files[@]}"; do
            if has_ext "$f" "$PAGE_EXT"; then
                url=$(page_url "$f") || continue
                png=$(page_snapshot "$f" "$url")
                [ -s "$png" ] && items+=("$png")
            elif has_ext "$f" "$CONVERT_EXT"; then
                mapfile -t -O "${#items[@]}" items < <(expand_media "$f")
            else
                items+=("$f")
            fi
        done
        if [ "$stick_only" = no ]; then
            with_thisday "${items[@]}"
            with_dashboard "${ITEMS[@]}"
            items=("${ITEMS[@]}")
        fi
        # Names plus size and time, so a file replaced under the same name is picked up too.
        # (Not the page pictures' times: those change every few minutes, and mpv simply
        # shows the new picture next time round.)
        list=$(stat -c '%n %s %Y' "${files[@]}" 2>/dev/null; printf '%s\n' "${items[@]}")
        if [ ${#items[@]} -eq 0 ]; then
            stop_mpv; running_list=
        elif [ "$list" != "$running_list" ] || ! kill -0 "$MPV_PID" 2>/dev/null; then
            stop_mpv
            screen_setup
            start_mpv "${items[@]}"
            running_list=$list
            sleep 3
            if ! kill -0 "$MPV_PID" 2>/dev/null; then
                log "mpv closed right away (see the messages above); trying again in 30 seconds"
            fi
        fi
        refresh_pages "${files[@]}"   # mpv keeps playing meanwhile
        if [ ${#items[@]} -eq 0 ]; then sleep 5; else sleep "$pause"; fi
    done
}



sync_network() {
    # One copy at a time (the slideshow's own loop and "av-display --sync" could overlap).
    ( flock -w 900 9 || { log "another copy is still running"; exit 1; }
      sync_network_now ) 9>/run/av-display-sync.lock
}

sync_network_now() {
    # Copy the network folder to the SD card. Playing from the local copy keeps videos smooth
    # on a B+ (its network is slow) and keeps the slideshow going when the network is down.
    # Only changed files are copied; files deleted from the share are deleted from the copy.
    local creds=/run/av-display.credentials opts=ro,uid=0,gid=0
    # Accept the share written any common way: smb://server/share, \\server\share, //server/share
    local share
    share=$(printf '%s' "$NETWORK_SHARE" | sed -E 's#\\#/#g; s#^[Ss][Mm][Bb]:##; s#^/*#//#; s#/+$##')
    mkdir -p "$NET_MOUNT" "$NET_COPY"
    mountpoint -q "$NET_MOUNT" && umount -l "$NET_MOUNT"
    if [ -n "$NETWORK_USER" ]; then
        ( umask 077
          printf 'username=%s\npassword=%s\n' "$NETWORK_USER" "$NETWORK_PASSWORD" >"$creds"
          [ -n "$NETWORK_DOMAIN" ] && printf 'domain=%s\n' "$NETWORK_DOMAIN" >>"$creds" )
        opts+=",credentials=$creds"
    else
        opts+=",guest"
    fi
    [ -n "$NETWORK_OPTIONS" ] && opts+=",$NETWORK_OPTIONS"

    local err
    if ! err=$(mount -t cifs "$share" "$NET_MOUNT" -o "$opts" 2>&1); then
        log "could not open network folder $share: $err"
        rm -f "$creds"
        return 1
    fi
    rm -f "$creds"
    # Copy only photos and videos: Windows folders also hold system files (Thumbs.db,
    # desktop.ini) that are often locked, and one unreadable file makes rsync skip ALL
    # deletions. --ignore-errors makes it delete anyway if something still can't be read.
    # --modify-window: Windows/NAS file times are only accurate to 2 seconds.
    # Hidden files are skipped; rsync's own temporary files are hidden, so a half-copied
    # video is never shown. --delete-excluded also clears out anything else that was copied
    # by an older version of this program.
    local filters=() ext pat ch c
    for ext in $IMAGE_EXT $VIDEO_EXT $PAGE_EXT $CONVERT_EXT; do   # jpg -> --include=*.[jJ][pP][gG] (any letter case)
        pat=
        for (( c=0; c<${#ext}; c++ )); do
            ch=${ext:c:1}
            if [[ $ch == [a-z] ]]; then pat+="[$ch${ch^^}]"; else pat+=$ch; fi
        done
        filters+=("--include=*.$pat")
    done
    local out rc
    out=$(rsync -rt --delete --delete-excluded --ignore-errors --modify-window=2 \
          --itemize-changes --prune-empty-dirs \
          --exclude='.*' "${filters[@]}" --include='*/' --exclude='*' \
          "$NET_MOUNT/" "$NET_COPY/" 2>&1)
    rc=$?
    local copied deleted
    copied=$(grep -c '^>f' <<<"$out")
    deleted=$(grep -c '^\*deleting .*[^/]$' <<<"$out")
    if [ $rc -eq 0 ]; then
        if [ $(( copied + deleted )) -gt 0 ] || [ -n "$SYNC_VERBOSE" ]; then
            log "network folder checked: $copied copied, $deleted deleted"
        fi
    else
        # Usually a file still open on another computer, or the SD card is full.
        log "network folder copied with problems ($copied copied, $deleted deleted):" \
            "$(grep -v '^[>*.c]' <<<"$out" | tail -3)"
    fi
    umount -l "$NET_MOUNT"
}

drive_sync() {   # copy the Google Drive folder (only what changed)
    python3 -I "$LIB/drive.py" sync --folder "$DRIVE_FOLDER" --key "$GOOGLE_KEY_FILE" \
        --out "$DRIVE_COPY" "$@" 2>&1 | sed 's/^drive: /av-display: Google Drive: /' >&2
}

drive_loop() {
    while true; do
        drive_sync
        sleep $(( ${DRIVE_SYNC_MINUTES:-2} > 0 ? ${DRIVE_SYNC_MINUTES:-2} * 60 : 120 ))
    done
}

sync_loop() {
    while true; do
        sync_network
        sleep $(( NETWORK_SYNC_MINUTES * 60 ))
    done
}

pick_folder() {
    # A USB stick with a folder called "slideshow" (or files at the top) wins over MEDIA_DIR.
    if [ "$USE_USB" = yes ]; then
        if ! mountpoint -q "$USB_MOUNT"; then
            local dev
            for dev in /dev/sd[a-z]1 /dev/sd[a-z]; do
                [ -b "$dev" ] || continue
                mkdir -p "$USB_MOUNT"
                mount -o ro "$dev" "$USB_MOUNT" 2>/dev/null && break
            done
        else
            local src
            src=$(findmnt -n -o SOURCE "$USB_MOUNT" 2>/dev/null)
            if [ ! -b "$src" ] || ! ls "$USB_MOUNT" >/dev/null 2>&1; then
                umount -l "$USB_MOUNT" 2>/dev/null   # stick was pulled out
            fi
        fi
        if mountpoint -q "$USB_MOUNT"; then
            local on=$USB_MOUNT
            [ -d "$USB_MOUNT/$USB_FOLDER" ] && on=$USB_MOUNT/$USB_FOLDER
            # (a stick with nothing to show, like one left in by mistake, is ignored)
            if [ -n "$(list_media "$on" | head -n 1)" ]; then echo "$on"; return; fi
        fi
    fi
    if [ -n "$NETWORK_SHARE" ] && [ -n "$(ls -A "$NET_COPY" 2>/dev/null)" ]; then
        echo "$NET_COPY"; return
    fi
    echo "$MEDIA_DIR"
}

media_for() {   # media_for FOLDER -> its files plus the uploaded ones and Google Drive's, in name order
    # Uploads and the Drive folder are shown with the network folder or MEDIA_DIR; a USB
    # stick still replaces all.
    if [ "${1#"$USB_MOUNT"}" = "$1" ]; then
        { list_media "$1"
          [ -d "$UPLOAD_DIR" ] && [ "$1" != "$UPLOAD_DIR" ] && list_media "$UPLOAD_DIR"
          [ -n "$DRIVE_FOLDER" ] && list_media "$DRIVE_COPY"
        } | awk -F/ '{ print $NF "\t" $0 }' | sort | cut -f2-
    else
        list_media "$1"
    fi
}

convert_slides() {   # convert_slides FILE -> the pictures to show for it (PDF pages, iPhone photo)
    # Made once (kept by name, size and time) and reused; a file that can't be converted is
    # skipped. The converting is done as PAGE_USER on a copy, since the file could be anything.
    local f=$1 key dir tmp ext runas=() n=0 out
    key=$(stat -c '%n %s %Y' "$f" 2>/dev/null | md5sum | cut -c1-16)
    dir=$CONVERT_DIR/$key
    if [ ! -e "$dir/.done" ]; then
        rm -rf "$dir" "$dir.tmp"
        mkdir -p "$dir.tmp" || return 0
        if [ "$(stat -c %s "$f" 2>/dev/null || echo 0)" -gt $(( 300 * 1024 * 1024 )) ]; then
            log "skipping $f: over 300 MB"
            touch "$dir.tmp/.done"; mv "$dir.tmp" "$dir"; return 0
        fi
        ext=${f##*.}; ext=${ext,,}
        cp "$f" "$dir.tmp/source.$ext" 2>/dev/null
        if [ -n "$PAGE_USER" ] && id "$PAGE_USER" >/dev/null 2>&1; then
            chown -R "$PAGE_USER" "$dir.tmp"
            runas=(runuser -u "$PAGE_USER" --)
        fi
        case $ext in
            pdf)   # each page a slide, sized for the screen (a portrait page fills the height)
                nice -n 10 timeout 300 "${runas[@]}" pdftoppm -png -l "${PDF_MAX_PAGES:-20}" \
                    -scale-to "$(awk -v s="$(screen_scale)" 'BEGIN { printf "%d", 1920 * s }')" \
                    "$dir.tmp/source.pdf" "$dir.tmp/page" >/dev/null 2>&1 ;;
            heic|heif)   # iPhone photos (only the photo itself, not its depth map)
                nice -n 10 timeout 120 "${runas[@]}" heif-convert -q 92 \
                    "$dir.tmp/source.$ext" "$dir.tmp/photo.jpg" >/dev/null 2>&1
                if [ ! -s "$dir.tmp/photo.jpg" ]; then   # (a burst: its first picture)
                    out=$(ls "$dir.tmp"/photo-*.jpg 2>/dev/null | grep -v -e depth -e urn | head -n 1)
                    [ -n "$out" ] && mv "$out" "$dir.tmp/photo.jpg"
                fi
                rm -f "$dir.tmp"/photo-* ;;
            webp)
                nice -n 10 timeout 120 "${runas[@]}" python3 -I -c '
import sys
from PIL import Image, ImageOps
im = ImageOps.exif_transpose(Image.open(sys.argv[1]))
im.convert("RGB").save(sys.argv[2], quality=92)' "$dir.tmp/source.webp" "$dir.tmp/photo.jpg" >/dev/null 2>&1 ;;
        esac
        rm -f "$dir.tmp"/source.*
        n=$(ls "$dir.tmp" | grep -c -E '\.(png|jpg)$')
        if [ "$n" -eq 0 ]; then
            log "could not show $f (not a readable ${ext^^} file, or its converter is missing)"
        fi
        touch "$dir.tmp/.done"
        mv "$dir.tmp" "$dir"
    fi
    touch "$dir"   # still in use (unused ones are cleared out after 3 days)
    find "$dir" -maxdepth 1 \( -name '*.png' -o -name '*.jpg' \) | sort
}

expand_media() {   # expand_media FILES... -> the same, with PDFs and iPhone photos as their pictures
    local f
    for f in "$@"; do
        if has_ext "$f" "$CONVERT_EXT"; then convert_slides "$f"; else printf '%s\n' "$f"; fi
    done
    find "$CONVERT_DIR" -mindepth 1 -maxdepth 1 -mtime +3 -exec rm -rf {} + 2>/dev/null
}

list_media() {
    local f
    find "$1" -type f ! -name '.*' 2>/dev/null | sort | while IFS= read -r f; do
        if has_ext "$f" "$IMAGE_EXT" || has_ext "$f" "$VIDEO_EXT" || has_ext "$f" "$PAGE_EXT" ||
           has_ext "$f" "$CONVERT_EXT"; then
            echo "$f"
        fi
    done
}

play_list() {   # plays the list once: each run of photos in one fbi, videos in between
    local f photos=()
    for f in "$@"; do
        [ -f "$f" ] || continue
        if has_ext "$f" "$VIDEO_EXT"; then
            [ ${#photos[@]} -gt 0 ] && show_images "${photos[@]}"
            photos=()
            play_video "$f"
        else
            photos+=("$f")
        fi
    done
    [ ${#photos[@]} -gt 0 ] && show_images "${photos[@]}"
}

if [ "$1" = --web-password ]; then
    exec python3 -I "$LIB/web.py" password
fi

if [ "$1" = --sync ]; then
    [ -n "$NETWORK_SHARE" ] || { echo "NETWORK_SHARE is not set in $CONF"; exit 1; }
    SYNC_VERBOSE=1 sync_network; ls -lhR "$NET_COPY"
    exit
fi

if [ "$1" = --drive ]; then
    [ -n "$DRIVE_FOLDER" ] || { echo "DRIVE_FOLDER is not set in $CONF"; exit 1; }
    drive_sync --verbose; ls -lhR "$DRIVE_COPY"
    exit
fi

if [ "$1" = --decorations ]; then   # when each decoration theme comes on (this year)
    dashboard_args
    python3 -I "$LIB/dashboard.py" calendar "${DASH_ARGS[@]}"
    exit
fi

if [ "$1" = --dashboard ]; then
    [ -n "$DASHBOARD_SHEETS$DASHBOARD_CALENDARS" ] || { echo "Set DASHBOARD_SHEETS or DASHBOARD_CALENDARS in $CONF"; exit 1; }
    dashboard_args
    python3 -I "$LIB/dashboard.py" check "${DASH_ARGS[@]}"
    exit
fi

if [ "$1" = --thisday ]; then
    thisday_args
    python3 -I "$LIB/thisday.py" check "${THISDAY_ARGS[@]}"
    exit
fi

if [ "$1" = --weather ]; then
    if [ -z "$WEATHER_ZIP" ] && [ -z "$WEATHER_LAT" ]; then
        echo "Set WEATHER_ZIP (or WEATHER_LAT and WEATHER_LON) in $CONF"; exit 1
    fi
    mkdir -p "$RUN_DIR" "$STATE_DIR"
    update_weather
    exit
fi

if [ -n "$NETWORK_SHARE" ]; then
    sync_loop &
    SYNC_PID=$!
fi
if [ -n "$DRIVE_FOLDER" ]; then
    drive_loop &
    DRIVE_PID=$!
fi

trap '[ -n "$SYNC_PID" ] && kill "$SYNC_PID" 2>/dev/null; [ -n "$DRIVE_PID" ] && kill "$DRIVE_PID" 2>/dev/null; [ -n "$WEATHER_PID" ] && kill "$WEATHER_PID" 2>/dev/null; [ -n "$DASH_PID" ] && kill "$DASH_PID" 2>/dev/null; [ -n "$THISDAY_PID" ] && kill "$THISDAY_PID" 2>/dev/null; stop_image; stop_mpv; setterm --default --cursor on >"$TTY" 2>/dev/null; clear >"$TTY" 2>/dev/null; exit 0' TERM INT
screen_setup

run_classic() {
    LOOP_LIST=   # the photo list the looping fbi is showing (photos-only folders)

    while true; do
        folder=$(pick_folder)
        # Web pages (.url) need a Pi 4/5; skip them here.
        mapfile -t files < <(media_for "$folder" | grep -vi '\.url$')
        mapfile -t files < <(expand_media "${files[@]}")
        if [ ${#files[@]} -eq 0 ]; then
            stop_image; LOOP_LIST=
            log "no photos or videos in $folder; checking again in 30 seconds"
            sleep 30
            continue
        fi

        has_video=no
        for f in "${files[@]}"; do has_ext "$f" "$VIDEO_EXT" && has_video=yes && break; done

        if [ $has_video = no ]; then
            # Photos only: leave one fbi looping through them (no break at all, even with a single
            # photo), and only restart it when the files change.
            # Names plus size and time, so a photo replaced under the same name is shown too.
            list=$(stat -c '%n %s %Y' "${files[@]}" 2>/dev/null)
            if [ "$list" != "$LOOP_LIST" ] || ! kill -0 "$FBI_PID" 2>/dev/null; then
                stop_image
                if [ "$SHUFFLE" = yes ]; then start_fbi -u "${files[@]}"; else start_fbi "${files[@]}"; fi
                LOOP_LIST=$list
            fi
            sleep 30
            continue
        fi

        stop_image; LOOP_LIST=
        if [ "$SHUFFLE" = yes ]; then
            mapfile -t files < <(printf '%s\n' "${files[@]}" | shuf)
        fi
        play_list "${files[@]}"
    done
}

if use_mpv; then run_mpv; else run_classic; fi
