#!/bin/bash
# Installs AV Display on Raspberry Pi OS (Lite). Run from this folder: sudo ./install.sh
set -e
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"

USER_NAME=${SUDO_USER:-pi}
HOME_DIR=$(getent passwd "$USER_NAME" | cut -d: -f6)

# This folder should belong to the user, not root (after a "sudo git clone"), or the next
# "git pull" stops with "detected dubious ownership in repository".
if [ -n "$SUDO_USER" ] && [ -d .git ] && [ "$(stat -c %U .)" != "$SUDO_USER" ]; then
    chown -R "$SUDO_USER": . && echo "This folder now belongs to $SUDO_USER (so git pull works)"
fi

echo "== Installing programs"
apt-get update
apt-get install -y fbi cifs-utils rsync python3
# PDFs (each page a slide) and iPhone photos (.heic) are turned into pictures first.
apt-get install -y poppler-utils || echo "Could not install poppler-utils: PDFs won't be shown."
apt-get install -y libheif-examples || echo "Could not install libheif-examples: iPhone photos (.heic) won't be shown."
# (newer OS versions ship the iPhone photo decoder separately; older ones have it built in)
apt-get install -y libheif-plugin-libde265 2>/dev/null || true
MODEL=$(tr -d '\0' </proc/device-tree/model 2>/dev/null)
case "$MODEL" in
    *"Pi 4"*|*"Pi 5"*|*"Pi 400"*|*"Pi 500"*) NEW_PI=yes ;;
    *) NEW_PI=no ;;
esac
if [ $NEW_PI = no ] && apt-cache show omxplayer >/dev/null 2>&1; then
    # Older OS (Buster) on a Pi 1/2/3: omxplayer + fbi. No info bar or web pages.
    apt-get install -y omxplayer
    MPV_MODE=no
else
    # Pi 4/5, or a Pi 2/3 on the current OS: mpv plays photos and videos, with the info bar
    # and web pages.
    echo "Using mpv for photos and videos${MODEL:+ ($MODEL)}."
    apt-get install -y mpv
    MPV_MODE=yes
fi
if [ $MPV_MODE = yes ]; then
    # Info bar (weather) and web pages: fonts, Python, and Chromium to take pictures of pages.
    apt-get install -y fonts-dejavu-core python3
    # Dashboard: reading Google Sheets.
    apt-get install -y python3-google-auth python3-requests || \
        echo "Could not install the Google modules: the dashboard can't read Google Sheets."
    # Dashboard: cutting its picture up so long lists can scroll.
    apt-get install -y python3-pil || echo "Could not install Pillow: long dashboard lists won't scroll."
    if [ "$(uname -m)" = armv6l ]; then
        # Pi 1 / Zero: Chromium doesn't support these, and video is slow on this OS.
        echo "This Pi is too old for web pages, and for smooth video on this OS version:"
        echo "for a Pi 1 B+ use Raspberry Pi OS Legacy 'Buster' Lite instead (see README)."
    else
        apt-get install -y chromium || apt-get install -y chromium-browser || \
            echo "Could not install Chromium: web pages (.url files) won't be shown."
    fi
    # Chromium runs as this user, never as root.
    id avdisplay >/dev/null 2>&1 || \
        useradd --system --home-dir /var/lib/av-display --no-create-home --shell /usr/sbin/nologin avdisplay
fi

echo "== Installing AV Display"
install -m 755 av-display.sh /usr/local/bin/av-display
install -d /usr/local/lib/av-display /var/lib/av-display
install -m 644 infobar.lua weather.py dashboard.py web.py thisday.py drive.py /usr/local/lib/av-display/
# The school's own "This day in history" list (edit thisday.csv here, then run this again).
install -m 644 thisday.csv /usr/local/lib/av-display/
# The school website's fonts: for the pages (Chromium) and the clock (mpv).
install -d /usr/local/lib/av-display/fonts /usr/local/share/fonts/av-display
install -m 644 fonts/* /usr/local/lib/av-display/fonts/
install -m 644 fonts/*.ttf /usr/local/share/fonts/av-display/
command -v fc-cache >/dev/null && fc-cache -f /usr/local/share/fonts/av-display >/dev/null 2>&1
# The school's logo for the dashboard, unless one was already uploaded on the settings page.
[ -f /var/lib/av-display/logo.png ] || install -m 644 logo.png /var/lib/av-display/logo.png
if [ -f /etc/av-display.conf ]; then
    echo "Keeping your existing /etc/av-display.conf"
    if ! grep -q '^NETWORK_SHARE=' /etc/av-display.conf; then
        sed -n '/^# ---- Network folder/,$p' av-display.conf >>/etc/av-display.conf
        echo "Added the network folder settings to /etc/av-display.conf"
    fi
    if ! grep -q '^PLAYER=' /etc/av-display.conf; then
        sed -n '/^# ---- Player/,/^# ---- Info bar/{/^# ---- Info bar/!p}' av-display.conf \
            >>/etc/av-display.conf
        echo "Added the player settings to /etc/av-display.conf"
    fi
    if ! grep -q '^INFO_BAR=' /etc/av-display.conf; then
        sed -n '/^# ---- Info bar/,/^# ---- Dashboard/{/^# ---- Dashboard/!p}' av-display.conf \
            >>/etc/av-display.conf
        echo "Added the info bar, weather and web page settings to /etc/av-display.conf"
    fi
    if ! grep -q '^DASHBOARD=' /etc/av-display.conf; then
        sed -n '/^# ---- Dashboard/,/^# ---- Network/{/^# ---- Network/!p}' av-display.conf \
            >>/etc/av-display.conf
        echo "Added the dashboard settings to /etc/av-display.conf"
    elif ! grep -q '^DASHBOARD_CALENDARS=' /etc/av-display.conf; then
        # Added later: put it after DASHBOARD_SHEETS.
        sed -n '/^# Google Calendars/,/^DASHBOARD_CALENDARS=/p' av-display.conf >/tmp/av-cal.$$
        sed -i '/^DASHBOARD_SHEETS=/r /tmp/av-cal.'$$ /etc/av-display.conf
        rm -f /tmp/av-cal.$$
        echo "Added the Google Calendar setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD=' /etc/av-display.conf && ! grep -q '^DASHBOARD_DECORATIONS=' /etc/av-display.conf; then
        # Added later: logo and decorations, after DASHBOARD_TITLE.
        sed -n '/^# A logo before the title/,/^DASHBOARD_DECORATIONS=/p' av-display.conf >/tmp/av-deco.$$
        sed -i '/^DASHBOARD_TITLE=/r /tmp/av-deco.'$$ /etc/av-display.conf
        rm -f /tmp/av-deco.$$
        echo "Added the logo and seasonal decoration settings to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD=' /etc/av-display.conf && ! grep -q '^DASHBOARD_THEME=' /etc/av-display.conf; then
        sed -n '/^# Colours: hudson/,/^DASHBOARD_HIGHLIGHT=/p' av-display.conf >/tmp/av-col.$$
        sed -i '/^DASHBOARD_DECORATIONS=/r /tmp/av-col.'$$ /etc/av-display.conf
        rm -f /tmp/av-col.$$
        echo "Added the dashboard colour settings to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_DECORATIONS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_BREAK_FIREWORKS=' /etc/av-display.conf; then
        sed -i 's/^DASHBOARD_DECORATIONS=both\b/DASHBOARD_DECORATIONS=winter/' /etc/av-display.conf
        printf '%s\n' "DASHBOARD_BREAK_FIREWORKS=yes" >/tmp/av-fw.$$
        sed -i '/^DASHBOARD_DECORATIONS=/r /tmp/av-fw.'$$ /etc/av-display.conf
        rm -f /tmp/av-fw.$$
        echo "Added the holiday decoration themes to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_BREAK_FIREWORKS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_SEASONS=' /etc/av-display.conf; then
        grep '^DASHBOARD_SEASONS=' av-display.conf >/tmp/av-se.$$
        sed -i '/^DASHBOARD_BREAK_FIREWORKS=/r /tmp/av-se.'$$ /etc/av-display.conf
        rm -f /tmp/av-se.$$
        echo "Added the spring and fall decorations setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_SEASONS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_HOLIDAY_COLOURS=' /etc/av-display.conf; then
        grep -E '^(# auto: an event today|DASHBOARD_EVENT_THEMES=|DASHBOARD_HOLIDAY_COLOURS=)' av-display.conf >/tmp/av-hc.$$
        sed -i '/^DASHBOARD_SEASONS=/r /tmp/av-hc.'$$ /etc/av-display.conf
        rm -f /tmp/av-hc.$$
        echo "Added the event themes and theme colours settings to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_HOLIDAY_COLOURS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_DUCKS=' /etc/av-display.conf; then
        sed -n "/^# April Fools' Day (auto/,/^DASHBOARD_PEEK_MINUTES=/p" av-display.conf >/tmp/av-af.$$
        sed -i '/^DASHBOARD_HOLIDAY_COLOURS=/r /tmp/av-af.'$$ /etc/av-display.conf
        rm -f /tmp/av-af.$$
        echo "Added the April Fools' Day decorations to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_FETCH_MINUTES=' /etc/av-display.conf && ! grep -q '^DASHBOARD_SCROLL=' /etc/av-display.conf; then
        grep '^DASHBOARD_SCROLL=' av-display.conf >/tmp/av-scroll.$$
        sed -i '/^DASHBOARD_FETCH_MINUTES=/r /tmp/av-scroll.'$$ /etc/av-display.conf
        rm -f /tmp/av-scroll.$$
        echo "Added the scrolling-lists setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_SCROLL=' /etc/av-display.conf && ! grep -q '^DASHBOARD_UPCOMING_DAYS=' /etc/av-display.conf; then
        grep -E '^DASHBOARD_(UPCOMING_DAYS|EMPTY_SLIDE)=' av-display.conf >/tmp/av-up.$$
        sed -i '/^DASHBOARD_SCROLL=/r /tmp/av-up.'$$ /etc/av-display.conf
        rm -f /tmp/av-up.$$
        echo "Added the days-ahead and empty-box photo settings to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_EMPTY_SLIDE=' /etc/av-display.conf && ! grep -q '^THISDAY=' /etc/av-display.conf; then
        sed -n '/^# ---- This Day in History/,/^THISDAY_APRIL_FOOLS=/p' av-display.conf | sed '1s/^/\n/' >/tmp/av-td.$$
        sed -i '/^DASHBOARD_EMPTY_SLIDE=/r /tmp/av-td.'$$ /etc/av-display.conf
        rm -f /tmp/av-td.$$
        echo "Added the This Day in History slide to /etc/av-display.conf"
    elif grep -q '^THISDAY_WIKIPEDIA=' /etc/av-display.conf && ! grep -q '^THISDAY_APRIL_FOOLS=' /etc/av-display.conf; then
        grep -B1 '^THISDAY_APRIL_FOOLS=' av-display.conf >/tmp/av-af.$$
        sed -i '/^THISDAY_WIKIPEDIA=/r /tmp/av-af.'$$ /etc/av-display.conf
        rm -f /tmp/av-af.$$
        echo "Added the April Fools' Day setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_BETWEEN_PERIODS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_BETWEEN_TITLE=' /etc/av-display.conf; then
        grep -E '^DASHBOARD_(BETWEEN_TITLE|BETWEEN_COLOUR|COUNTDOWN|HURRY_SECONDS)=' av-display.conf >/tmp/av-cd.$$
        sed -i '/^DASHBOARD_BETWEEN_PERIODS=/r /tmp/av-cd.'$$ /etc/av-display.conf
        rm -f /tmp/av-cd.$$
        echo "Added the countdown to the bell to /etc/av-display.conf"
    elif grep -q '^DASHBOARD_HURRY_SECONDS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_COUNTDOWN=' /etc/av-display.conf; then
        grep '^DASHBOARD_COUNTDOWN=' av-display.conf >/tmp/av-cd.$$
        sed -i '/^DASHBOARD_BETWEEN_TITLE=/r /tmp/av-cd.'$$ /etc/av-display.conf
        rm -f /tmp/av-cd.$$
        echo "Added the countdown on/off setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_COUNTDOWN=' /etc/av-display.conf && ! grep -q '^DASHBOARD_BETWEEN_COLOUR=' /etc/av-display.conf; then
        grep '^DASHBOARD_BETWEEN_COLOUR=' av-display.conf >/tmp/av-bc.$$
        sed -i '/^DASHBOARD_BETWEEN_TITLE=/r /tmp/av-bc.'$$ /etc/av-display.conf
        rm -f /tmp/av-bc.$$
        echo "Added the between-classes colour setting to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_SEASONS=' /etc/av-display.conf && ! grep -q '^DASHBOARD_AUTO_THEMES=' /etc/av-display.conf; then
        # The checklist of automatic decorations takes over "Spring and fall" and "Fireworks
        # before a break" (their current choice is kept: unticked if they were no).
        auto=winter,valentine,stpatrick,piday,spring,aprilfools,july4,constitution,autumn,events,breaks
        if grep -qE '^DASHBOARD_SEASONS=("|'"'"')?no' /etc/av-display.conf; then
            auto=${auto/,spring/}; auto=${auto/,autumn/}
            sed -i -E 's/^DASHBOARD_SEASONS=("|'"'"')?no("|'"'"')?/DASHBOARD_SEASONS=yes/' /etc/av-display.conf
        fi
        if grep -qE '^DASHBOARD_BREAK_FIREWORKS=("|'"'"')?no' /etc/av-display.conf; then
            auto=${auto/,breaks/}
            sed -i -E 's/^DASHBOARD_BREAK_FIREWORKS=("|'"'"')?no("|'"'"')?/DASHBOARD_BREAK_FIREWORKS=yes/' /etc/av-display.conf
        fi
        sed -n '/^# auto: which decorations come on by themselves/,/^DASHBOARD_THEME_DATES=/p' av-display.conf |
            sed "s/^DASHBOARD_AUTO_THEMES=.*/DASHBOARD_AUTO_THEMES=$auto/" >/tmp/av-auto.$$
        sed -i '/^DASHBOARD_SEASONS=/r /tmp/av-auto.'$$ /etc/av-display.conf
        rm -f /tmp/av-auto.$$
        echo "Added the checklist of automatic decorations, and your own dates, to /etc/av-display.conf"
    fi
    if grep -q '^USB_FOLDER=' /etc/av-display.conf && ! grep -q '^USB_DASHBOARD=' /etc/av-display.conf; then
        grep -B2 '^USB_DASHBOARD=' av-display.conf >/tmp/av-usb.$$
        sed -i '/^USB_FOLDER=/r /tmp/av-usb.'$$ /etc/av-display.conf
        rm -f /tmp/av-usb.$$
        echo "Added USB_DASHBOARD to /etc/av-display.conf (a USB stick is now shown on its own)"
    fi
    if grep -q '^NETWORK_SYNC_MINUTES=' /etc/av-display.conf && ! grep -q '^DRIVE_FOLDER=' /etc/av-display.conf; then
        sed -n '/^# ---- Google Drive folder/,/^DRIVE_SYNC_MINUTES=/p' av-display.conf | sed '1s/^/\n/' >/tmp/av-drive.$$
        sed -i '/^NETWORK_SYNC_MINUTES=/r /tmp/av-drive.'$$ /etc/av-display.conf
        rm -f /tmp/av-drive.$$
        echo "Added the Google Drive folder settings to /etc/av-display.conf"
    fi
    if grep -q '^DASHBOARD_EMPTY_SLIDE=' /etc/av-display.conf && ! grep -q '^DASHBOARD_EMPTY_PICK=' /etc/av-display.conf; then
        sed -i 's/^DASHBOARD_EMPTY_SLIDE=yes\b.*/DASHBOARD_EMPTY_SLIDE=lessons/; s/^DASHBOARD_EMPTY_SLIDE=no\b.*/DASHBOARD_EMPTY_SLIDE=no/' /etc/av-display.conf
        grep -A2 '^DASHBOARD_EMPTY_PICK=' av-display.conf >/tmp/av-pick.$$
        sed -i '/^DASHBOARD_EMPTY_SLIDE=/r /tmp/av-pick.'$$ /etc/av-display.conf
        rm -f /tmp/av-pick.$$
        echo "Added the fixed-picture choice for an empty lessons box to /etc/av-display.conf"
    fi
    if grep -q '^NETWORK_SYNC_MINUTES=15$' /etc/av-display.conf; then
        sed -i 's/^NETWORK_SYNC_MINUTES=15$/NETWORK_SYNC_MINUTES=2/' /etc/av-display.conf
        echo "Network folder is now checked every 2 minutes (was the old default of 15)"
    fi
else
    sed "s#/home/pi/media#$HOME_DIR/media#" av-display.conf >/etc/av-display.conf
fi
# Root-only: it can hold the network folder password.
chmod 600 /etc/av-display.conf
[ -f /etc/av-display-google.json ] && chmod 600 /etc/av-display-google.json
mkdir -p "$HOME_DIR/media"
chown "$USER_NAME": "$HOME_DIR/media"

echo "== Pi settings for video"
BOOT=/boot/config.txt
[ -f /boot/firmware/config.txt ] && BOOT=/boot/firmware/config.txt
if [ $NEW_PI = no ] && command -v omxplayer >/dev/null; then
    # omxplayer needs video memory and the older graphics driver.
    grep -q '^gpu_mem=' "$BOOT" || echo 'gpu_mem=128' >>"$BOOT"
    sed -i 's/^dtoverlay=vc4-kms-v3d/#dtoverlay=vc4-kms-v3d/; s/^dtoverlay=vc4-fkms-v3d/#dtoverlay=vc4-fkms-v3d/' "$BOOT"
fi
# Keep the TV signal on even if no TV was connected at power-on.
grep -q '^hdmi_force_hotplug=' "$BOOT" || echo 'hdmi_force_hotplug=1' >>"$BOOT"
CMDLINE=/boot/cmdline.txt
[ -f /boot/firmware/cmdline.txt ] && CMDLINE=/boot/firmware/cmdline.txt
# No screen blanking, no boot messages or logo on the screen.
grep -q 'consoleblank=0' "$CMDLINE" || sed -i '1 s/$/ consoleblank=0 logo.nologo quiet loglevel=1 vt.global_cursor_default=0/' "$CMDLINE"

echo "== Starting at power-on"
install -m 644 av-display.service /etc/systemd/system/av-display.service
install -m 644 av-display-web.service /etc/systemd/system/av-display-web.service
systemctl daemon-reload
systemctl enable av-display.service
systemctl enable av-display-web.service
systemctl restart av-display-web.service || true

echo "== Settings page"
if [ ! -f /etc/av-display-web.json ]; then
    if [ -t 0 ]; then
        echo "Choose a password for the settings page (at least 6 characters)."
        until python3 -I /usr/local/lib/av-display/web.py password; do :; done
    else
        PW=$(tr -dc 'a-km-z2-9' </dev/urandom | head -c 10)
        python3 -I /usr/local/lib/av-display/web.py password "$PW" >/dev/null
        echo "Settings page password: $PW   (change it with: sudo av-display --web-password)"
    fi
fi
ADDR=$(hostname -I 2>/dev/null | awk '{print $1}')
echo "Settings page: http://${ADDR:-$(hostname).local}/  (or http://$(hostname).local/)"

echo
echo "Done. Put photos and videos in $HOME_DIR/media (or on a USB stick), then: sudo reboot"
