# AV Display

A Raspberry Pi that turns on with the TV and plays an endless full-screen slideshow of the
**photos and videos** in a folder (or on a USB stick). No keyboard, mouse or desktop needed.

## Which Pi?

| | Pi 1 B+ (and Pi 2/3 if you want it simple) | Pi 3 B+ (and Pi 2/3) | Pi 4, Pi 5 |
|---|---|---|---|
| **OS** | Raspberry Pi OS (Legacy) Lite, **Buster** | Raspberry Pi OS **Lite**, the current one | Raspberry Pi OS **Lite (64-bit)**, the current one |
| **Plays with** | `omxplayer` + `fbi` | `mpv`, one smooth playlist | `mpv`, one smooth playlist |
| **Weather bar, web pages** | No | **Yes** (pages update a little slower) | Yes |
| **Videos** | H.264 .mp4, up to 1080p30 | H.264 .mp4, up to 1080p30 | H.264 up to 1080p60; **H.265 (HEVC) up to 4K** |
| **Power** | 5V 2A micro-USB | 5V 2.5A micro-USB | 15W USB-C (Pi 4), **27W USB-C (Pi 5)** |
| **HDMI cable** | Full-size HDMI | Full-size HDMI | **Micro-HDMI** to HDMI, port next to the power socket |

The program picks the right player by itself, so the same steps work on every model.

### Pi 3 B+

Use the **current** Raspberry Pi OS Lite to get the weather bar and web pages. Videos use the Pi 3's
H.264 decoder, so keep them to H.264 .mp4 at 1080p30 or less (convert others, see below). Taking a
picture of a web page takes the Pi 3 a while; if videos stutter while that happens, set
`PAGE_MINUTES=15`. If you'd rather keep a Pi 3 as simple and light as a B+ (no bar, no pages),
use Buster as for the B+.

### Pi 4 and Pi 5

Everything runs quickly. Photos at any size and 1080p videos in the usual formats (including most
phone videos) play as they are. For **4K**, use **H.265/HEVC** videos: both decode H.265 in
hardware, while 4K H.264 may stutter. There is no headphone jack on a Pi 5, so sound
goes through the TV.

## Will my Pi 1 B+ work?

**Yes, with the right setup.** The B+ is slow (single core, 512 MB), but it has a hardware video
decoder that plays **1080p H.264** smoothly. The catch is that only `omxplayer` uses that decoder,
and newer Raspberry Pi OS versions removed it. So on a B+:

| | |
|---|---|
| **OS** | **Raspberry Pi OS (Legacy) Lite, "Buster", 32-bit**. Not the newest version, not the desktop version. |
| **Videos** | **H.264 in .mp4**, **1080p or 720p**, up to 30 fps. Other formats (H.265/HEVC, VP9, most 4K, many phone videos) will stutter or not play: convert them first (see below). |
| **Photos** | JPG or PNG. Resize big camera photos to **1920×1080**: a 12-megapixel photo takes the B+ several seconds to open. |
| **SD card** | 8 GB or more. |
| **Power** | A good 5V 2A supply. |

On a Pi 2 or 3 the same steps work and everything is quicker.

Buster no longer gets security updates, so keep these display Pis on a trusted network
(or off the network once set up).

## Set up a Pi

1. On your computer, open **Raspberry Pi Imager** and choose your Pi model.
   - **Pi 3 B+, Pi 4 or Pi 5:** choose **Raspberry Pi OS (other) → Raspberry Pi OS Lite (64-bit)**, then go to step 2.
   - **Pi 1 B+** (or a Pi 2/3 you want to keep simple): choose **Raspberry Pi OS (other) → Raspberry Pi OS (Legacy) Lite**. If Imager doesn't offer Buster for
   your model, download *raspios_oldstable_lite_armhf* (2023-05-03, Buster) from
   downloads.raspberrypi.com/raspios_oldstable_lite_armhf/images/ and pick **Use custom** in Imager.
2. Under **Edit settings**: set a user name (`pi`) and password, Wi-Fi if needed, and on the Services
   tab **Enable SSH** so you can update it from your desk. Write the card.
3. Start the Pi with a keyboard and the TV connected (or SSH in), then:

   ```bash
   sudo apt update && sudo apt install -y git
   git clone https://github.com/ironoxider/pidisplay.git ~/pidisplay
   cd ~/pidisplay
   sudo ./install.sh
   ```

4. Put photos and videos in `/home/pi/media` (see below) and `sudo reboot`. The slideshow starts on
   its own a few seconds after power-on, every time.

To set up more Pis, either repeat this, or set up one and copy its SD card (Win32 Disk Imager /
`dd`) to the others.

## Updating

To get the latest version of AV Display on a Pi (your settings are kept):

```bash
cd ~/pidisplay && git pull
```
```bash
sudo ./install.sh && sudo systemctl restart av-display
```

**Moving a Pi over from the old Device Inventory copy** (`~/device-inventory/av-display`): clone this
repository and run the installer as in step 3 above. It keeps your `/etc/av-display.conf`, so the
network folder and other settings stay as they are. Afterwards you can delete the old copy with
`rm -rf ~/device-inventory` if that Pi doesn't run Device Inventory.

## Changing what's shown

- **USB stick (easiest):** put the files in a folder named `slideshow` on a USB stick and plug it in.
  While it's plugged in, the Pi shows the stick instead of `/home/pi/media`. Pull it out to go back.
  New files are picked up at the end of the current pass.
- **Network folder:** point the Pi at a shared folder on a server (see *Network folder* below). Every
  2 minutes it copies any changes onto its SD card and shows them. Several Pis can share one folder.
- **Copy to the Pi directly:** copy files into `/home/pi/media` with WinSCP / Cyberduck / `scp`
  (host `pi@<pi-name>.local`). Changes show on the next pass.
- **Order:** files play in name order, including sub-folders. Number them: `01-welcome.jpg`,
  `02-open-house.mp4`, ... Or set `SHUFFLE=yes`.

## Network folder

The Pi can show a shared folder from a Windows server or NAS (an SMB share, the kind you open as
`\\server\share`). It **copies** the folder onto its SD card and plays the copy. That keeps videos smooth
on a B+, whose network is slow, and the slideshow keeps going if the server or network is down.
Only photos and videos are copied, only when they change, and files deleted or replaced on the
share are deleted or replaced on the Pi too. Other files in the folder (Word documents,
`Thumbs.db`, ...) are ignored.

1. On the server, share the folder. A **read-only account** just for the displays is best
   (or allow guest access).
2. On the Pi, `sudo nano /etc/av-display.conf` and fill in the network section:

   ```
   NETWORK_SHARE="//fileserver/Media/Lobby TV"
   NETWORK_USER=avdisplay
   NETWORK_PASSWORD=the-password
   ```

   Turn the backslashes in `\\fileserver\Media\Lobby TV` into forward slashes, and keep the quotes if the
   path has spaces. Use the server's IP address (`//10.0.0.5/Media/Lobby TV`) if the name doesn't work.
3. Test it. This copies the folder now and lists what arrived, or says what went wrong:

   ```bash
   sudo av-display --sync
   ```

4. `sudo systemctl restart av-display`. It shows the network copy from then on, and checks for
   changes every `NETWORK_SYNC_MINUTES`.

If the test fails:
- *Permission denied*: wrong user name or password; on a domain, also set `NETWORK_DOMAIN`.
- *No such file or directory*: the server, share or folder name is wrong.
- *Host is down* / *Operation not supported* on an older NAS: add `NETWORK_OPTIONS=vers=2.0`
  (or `vers=1.0` for very old ones).
- *SD card full*: the copy has to fit on the card. Keep the folder smaller than the card's free
  space (`df -h /` shows it), or use a bigger card.

A plugged-in USB stick still takes priority over the network folder.

To see each copy as it happens: `journalctl -u av-display -f` (Ctrl+C to stop watching). A line
like `network folder checked: 2 copied, 1 deleted` appears whenever something changed.

## Weather bar and web pages (Pi 3 B+, 4, 5)

On a Pi 3 B+, 4 or 5 running the current OS, photos get a strip along the bottom with the **date, time and weather**
(*Monday, December 7   9:00 PM* on the left, *42°F Partly cloudy   High 48° Low 35°* on
the right). It isn't shown on
videos or web pages. The weather comes from Open-Meteo (free, no account) every 15 minutes for
`WEATHER_ZIP`. If the Pi loses its internet connection, the weather disappears after 3 hours rather
than showing an old forecast; the date and time stay.

Test the weather right away with `sudo av-display --weather`.

**Web pages** can be slides too. Put a `.url` file in the slideshow folder (USB stick, network
folder or `/home/pi/media`), next to the photos:

- **On Windows:** open the page in a browser and drag the little padlock next to the address into
  the folder. That makes a `.url` shortcut. Rename it to set its place in the order (e.g.
  `03-lunch-menu.url`).
- **Or by hand:** a text file named `something.url` with the address on one line:
  `https://www.example.com/menu`

The Pi takes a picture of the page every `PAGE_MINUTES` (5) and shows it like a photo, so it's
up to date within a few minutes but doesn't move (no animations or scrolling). Things to know:

- Only public pages work. Anything that needs a login shows the login page instead. Google Slides
  and Docs work if published (*File → Share → Publish to web*) and you use that link.
- The picture is the top 1920×1080 of the page. If the text is too small on the TV, set
  `PAGE_ZOOM=1.5` (or `2`).
- A new or changed `.url` file shows up within a minute or so; the first picture takes a few seconds.

On Buster (the Pi 1 B+ setup) `.url` files are skipped and there is no bar: that needs the current OS
and at least a Pi 3.

## Settings

Edit with `sudo nano /etc/av-display.conf`, then `sudo systemctl restart av-display`:

| Setting | Default | |
|---|---|---|
| `MEDIA_DIR` | `/home/pi/media` | Folder to show |
| `IMAGE_SECONDS` | `10` | Seconds per photo (videos play to the end) |
| `SHUFFLE` | `no` | `yes` for random order |
| `AUDIO` | `hdmi` | Video sound with omxplayer: `hdmi`, `local` (headphone jack), `both` |
| `USE_USB` | `yes` | Show a plugged-in USB stick instead |
| `USB_FOLDER` | `slideshow` | Folder on the stick (the whole stick if it isn't there) |
| `NETWORK_SHARE` | *(empty)* | Network folder, e.g. `"//server/share/folder"`; empty = off |
| `NETWORK_USER`, `NETWORK_PASSWORD` | *(empty)* | Account for the share; empty user = guest |
| `NETWORK_DOMAIN` | *(empty)* | Windows domain, if needed |
| `NETWORK_OPTIONS` | *(empty)* | Extra mount options, e.g. `vers=2.0` for an old NAS |
| `NETWORK_SYNC_MINUTES` | `2` | How often to check the share for changes |
| `PLAYER` | `auto` | `auto`, or force `mpv` / `omxplayer` |
| `INFO_BAR` | `yes` | Date/time/weather strip on photos (Pi 4/5) |
| `INFO_BAR_POSITION` | `bottom` | `bottom` or `top` |
| `CLOCK_24H` | `no` | `yes` for 14:30 instead of 2:30 PM |
| `WEATHER_ZIP` | `07030` | US ZIP code for the weather; empty = no weather |
| `WEATHER_LAT`, `WEATHER_LON` | *(empty)* | Location instead of a ZIP (outside the US) |
| `WEATHER_UNITS` | `F` | `F` or `C` |
| `WEATHER_MINUTES` | `15` | How often to update the weather |
| `PAGE_MINUTES` | `5` | How often to retake pictures of web pages |
| `PAGE_ZOOM` | `1` | Make web page text bigger, e.g. `1.5` |
| `MPV_OPTIONS` | *(empty)* | Extra mpv options, e.g. `"--drm-connector=HDMI-A-2"` for the second HDMI port, `"--video-rotate=90"` for a portrait screen |

`/etc/av-display.conf` can only be read by root, since it may hold the share's password.

## Converting videos for a B+ (a Pi 4/5 usually doesn't need this)

Free **HandBrake** (handbrake.fr): preset **Fast 1080p30** (or **Fast 720p30**), format MP4. Or with ffmpeg:

```bash
ffmpeg -i input.mov -c:v libx264 -profile:v high -level 4.0 -vf "scale=-2:1080" -r 30 -c:a aac -b:a 128k output.mp4
```

Shrink photos to 1920×1080 with any photo editor, or on a Mac/Linux with ImageMagick:

```bash
mogrify -resize 1920x1080\> *.jpg
```

## Troubleshooting

- **Black screen, no slideshow:** `sudo systemctl status av-display` and `journalctl -u av-display`.
  "no photos or videos in ..." means the folder is empty or the files have other extensions.
- **Video plays as a black screen or not at all on a B+:** the OS is too new (no `omxplayer`), or the
  video isn't H.264. Check with `which omxplayer`.
- **Photos take a long time to appear:** resize them to 1920×1080.
- **Pi 4/5: black screen, but the log shows no errors:** the TV may be on the second HDMI port. Move the
  cable to the port next to the power socket, or set `MPV_OPTIONS="--drm-connector=HDMI-A-2"`.
- **Pi 4/5: "mpv closed right away" in the log:** run the same thing by hand to see why:
  `sudo systemctl stop av-display` then `sudo mpv --vo=gpu --gpu-context=drm --fs /path/to/a/photo.jpg`
  (press `q` to quit). If it says it can't use the GPU, try `MPV_OPTIONS="--vo=drm"`.
- **Pi 4/5: no picture if the TV was off at power-on:** add
  ` video=HDMI-A-1:1920x1080@60D` to the end of the single line in `/boot/firmware/cmdline.txt`
  (on the same line, with a space before it), then reboot.
- **Pi 1–3: no picture if the TV was off at power-on:** the installer sets `hdmi_force_hotplug=1`; if the
  picture is the wrong size, add `hdmi_group=1` and `hdmi_mode=16` (1080p) to `/boot/config.txt`.
- **No weather in the bar:** run `sudo av-display --weather`. It shows the weather, or why not
  (usually no internet connection, or a ZIP code it can't find: then set `WEATHER_LAT`/`WEATHER_LON`).
- **A web page doesn't appear:** `journalctl -u av-display -n 40` says why ("no web address in ...",
  "could not load the web page ..."). Open the address on a computer that isn't signed in to check
  it's public.
- **Get a login screen back:** `sudo systemctl stop av-display` (or SSH in), then
  `sudo systemctl disable av-display` to stop it starting at power-on.

## Files

- `av-display.sh`: the slideshow (installed as `/usr/local/bin/av-display`)
- `av-display.conf`: settings (installed as `/etc/av-display.conf`)
- `av-display.service`: starts it at power-on on the TV screen
- `infobar.lua`: the date/time/weather strip (installed in `/usr/local/lib/av-display/`)
- `weather.py`: gets the weather for the strip (installed in `/usr/local/lib/av-display/`)
- `install.sh`: installs all of the above and the Pi settings
