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
| **Photos** | JPG or PNG (iPhone HEIC, WebP and PDF pages are converted, but slowly on a B+). Resize big camera photos to **1920×1080**: a 12-megapixel photo takes the B+ several seconds to open. |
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
  Within about 10 seconds (no reboot) the Pi shows only the stick: no dashboard, no history
  slide, not even between classes, just the clock in the corner. A single picture stays up until
  the stick is pulled out; then everything goes back to normal by itself. Handy for staff who need
  the screen for an event without going near the settings page. A stick with nothing to show is
  ignored. To keep the dashboard coming round with a stick in, set `USB_DASHBOARD=yes`; to ignore
  sticks altogether, `USE_USB=no`. New files are picked up at the end of the current pass.
- **Network folder:** point the Pi at a shared folder on a server (see *Network folder* below). Every
  2 minutes it copies any changes onto its SD card and shows them. Several Pis can share one folder.
- **Google Drive folder:** anyone who can edit a shared Drive folder can put Google Slides, Google
  Docs, photos, videos and PDFs in it, from any computer, Mac or PC (see *Google Drive folder* below).
  Edits to a Slides deck show within a few minutes.
- **Settings page:** open the Pi's address in a browser, go to **Photos and videos** and drag files
  in. They are shown along with the network folder (see *Settings page* below).
- **Copy to the Pi directly:** copy files into `/home/pi/media` with WinSCP / Cyberduck / `scp`
  (host `pi@<pi-name>.local`). Changes show on the next pass.
- **Order:** files play in name order, including sub-folders. Number them: `01-welcome.jpg`,
  `02-open-house.mp4`, ... Or set `SHUFFLE=yes`.
- **What can go in:** photos (`.jpg`, `.png`, `.gif`, `.bmp`, iPhone `.heic`, `.webp`), videos
  (`.mp4`, `.mov`, ...), **PDFs** and `.url` web pages. Each PDF page becomes a slide (the first
  `PDF_MAX_PAGES`, 20 by default): a landscape PDF, like slides saved from PowerPoint or Google
  Slides, fills the screen, a portrait flyer fills its height. PDFs and iPhone photos are turned
  into pictures once, the first time round (a few seconds), and kept. Anything else (Word files,
  spreadsheets, ...) is simply skipped, and so is a damaged file (the log says which).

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

## Google Drive folder

The Pi can also show a Google Drive folder, with whatever is in the folder joining the slideshow:

- **Google Slides**: each slide becomes a slide on the screen (16:9 decks fill it). Edit the deck and
  the screen catches up within a few minutes.
- **Google Docs**: each page becomes a slide (like a PDF; letter-size pages have small print, so
  Slides work better for a lobby).
- **Photos, videos, PDFs**, iPhone photos, `.url` web pages, in sub-folders too, and shortcuts to
  files elsewhere in Drive. Anything else (Sheets, Word files, ...) is skipped.

Like the network folder, the Pi **copies** the folder (only what changed, every
`DRIVE_SYNC_MINUTES`) and plays the copy, so the screen keeps going if the internet drops. Files
play in name order together with everything else; number them (`01 Welcome`, `02 Open House`)
to set the order. A plugged-in USB stick still takes priority.

1. The Pi reads Drive with the same Google key as the dashboard. If you don't have one yet, follow
   *Letting the Pi read the sheet* below (steps 1 to 5). In the Google Cloud project, also turn on
   the Drive API: **APIs & Services > Library > Google Drive API > Enable**.
2. Make a **new folder just for the screen** (e.g. "Lobby Screen"). Don't share a folder or shared
   drive that holds anything else: the Pi can read everything shared with it.
3. Share the folder with the key's e-mail address (shown on the settings page, under *Google key*)
   as a **Viewer**, unticking "Notify". Share it as **Editor** with the staff who should be able to
   put things on the screen.
4. On the settings page, paste the folder's link (from the browser's address bar) into
   **Google Drive folder > Folder link** and save. (Or `DRIVE_FOLDER=` in `/etc/av-display.conf`.)

`sudo av-display --drive` copies the folder right away and lists what's on the Pi, or says what's
wrong: not shared with the key's address, the Drive API not turned on, no internet. While running,
problems show in the log (settings page > Log) as lines starting with `Google Drive:`.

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

## Dashboard: today's schedule and weather (Pi 3 B+, 4, 5)

A "Today" slide for the big screen, rebuilt every 20 seconds:

- **Header:** school name, date and a live clock.
- **Now:** the current period and when the next one starts.
- **During a period:** the music lessons (and clubs) in that period.
- **Between classes:** "Head to class" (`DASHBOARD_BETWEEN_TITLE`) and a live countdown to the next
  bell, which turns red and flashes for the last minute (`DASHBOARD_HURRY_SECONDS`), in the theme's highlight colour or your own
  (`DASHBOARD_BETWEEN_COLOUR`), plus the next
  period's lessons. The countdown also runs in the last 10 minutes before the first bell. Turn it
  off with `DASHBOARD_COUNTDOWN=no` (the box then just says when the next period starts). The slideshow pauses, so only the dashboard is shown until the bell
  (`DASHBOARD_BETWEEN_PERIODS`).
- **Before school:** the whole day. **After school:** any after-school lessons still to come, then tomorrow's lessons, and tonight's events.
  **Weekends and "No School" days:** when school is back and what's coming up.
- **Coming up:** the rest of today's events, assemblies, clubs and games (from the sheet or Google
  Calendar), in time order, then the next `DASHBOARD_UPCOMING_DAYS` days (7), each under its own
  heading ("Tomorrow", "Monday Dec 14"). Finished ones drop off. Weekly clubs are only listed
  for today, and a break that lasts several days is listed once, on its first day.
  `DASHBOARD_UPCOMING_DAYS=0` lists today only.
- **No lessons or clubs to show?** That box shows a photo instead, with the same rounded
  corners. `DASHBOARD_EMPTY_PICK=rotate` goes through the slideshow's photos in name order (not
  at random), a new one every 2 minutes. Videos, PDF pages and web pages are skipped.
  `DASHBOARD_EMPTY_PICK=fixed` always shows the picture uploaded on the settings page under
  **Picture for an empty box**, so it stays put between classes. With no picture uploaded,
  it shows the first photo by name. `DASHBOARD_EMPTY_SLIDE` picks the box: `lessons` (the
  default), `events`, `both` (one photo across the two boxes when both are empty) or `no`
  (the box says "Nothing scheduled."). **Test the dashboard sheets and calendars** ends with a
  line saying which photo is showing, or why there isn't one.
- **Weather:** now, the next hours and 5 days, for `WEATHER_ZIP`.

The rest of the time it is shown first and then after every `DASHBOARD_EVERY` photos/videos. With
`DASHBOARD_SHEETS` empty it still works, as a clock and weather screen.

**Long lists scroll.** When the lessons or the "Coming up" list don't fit their box, the list scrolls
slowly upwards (with a pause at the top each time round) instead of stopping at "+ 3 more". Each
time the dashboard comes round again, it carries on where it left off. Set `DASHBOARD_SCROLL=no`
to turn this off. (It needs the `python3-pil` package, which the installer adds. While a list
scrolls, the snow falls behind the boxes.)

### Logo and seasonal decorations

- **Logo:** on the settings page, under **Logo (for the dashboard)**, choose the picture. It is
  shown before the school name. A PNG with a see-through background in white or a light colour
  looks best on the dark blue header (about 300 pixels tall is plenty).
- **Decorations:** strings of twinkling lights along the top and bottom of the header, and
  something moving across the dashboard. They move: the Pi draws them live over the dashboard
  picture, and only on the dashboard slide, not on photos. Pick one on the settings page
  (**Decorations**) or with `DASHBOARD_DECORATIONS`:

  | Theme | Lights | Moving | With `auto` |
  |---|---|---|---|
  | `winter` | multicoloured | falling snow | 1 December - 6 January |
  | `valentine` | red, pink and white | drifting hearts | 7 - 14 February |
  | `science` | cyan, lime and magenta | rising bubbles and a few atoms | the day of the Science Fair |
  | `stpatrick` | green, gold and white | drifting shamrocks | 10 - 17 March |
  | `piday` | crust, cream, cherry and blueberry | pies, slices and the symbol π | 14 March (Pi Day) |
  | `aprilfools` | | ducks, and a picture that pops in (see below) | 1 April |
  | `spring` | a garland of flowers | a few monarch butterflies | 20 March - 15 June |
  | `fireworks` | red, white and blue | a few small fireworks (one or two at a time) | 1 - 4 July, and the last school day before a break |
  | `history` | red, white and blue bunting | stars and quill pens (a constitution theme) | 17 September (Constitution Day) and History Day |
  | `autumn` | orange, gold and red | tumbling maple leaves | 22 September - 30 November |
  | `none` | | | the rest of the year |

  `auto` (the default) changes them by itself. **Events bring their own theme** for the day:
  an event in the sheet or calendar whose title has "History Day" or "Constitution Day" in it
  brings `history`, "Science Fair" brings `science`, "Pi Day" brings `piday`. Add your own on the
  settings page (**Themes for events**, `DASHBOARD_EVENT_THEMES`), e.g. `field day=fireworks`.
  **Choose which ones come on by themselves** with the **Automatic decorations** checklist on the
  settings page (`DASHBOARD_AUTO_THEMES`): untick Valentine's, say, and Feb 7 - 14 stays plain.
  **Add the school's own days** in **Your own dates** (`DASHBOARD_THEME_DATES`), every year:
  `12/17=history` for History Day, `10/26-10/30=autumn` for a spirit week, `3/3=none` to keep a day
  plain. They win over the built-in dates (an event's theme still wins over them).
  **To see when each theme comes on**, press **When do the decorations come on?** on the settings
  page (or run `sudo av-display --decorations`). It lists today's theme and why, the dates for
  every theme, and the coming days from your sheets and calendars that bring one (History Day,
  the Science Fair, the last day before a break). If an event you expected isn't there, its
  name doesn't contain the words in **Themes for events**, or its date isn't in the sheet's
  Date column (calendars are only read 15 days ahead).
  **Each theme has its own colours** too: the header and highlight change to match (navy and
  gold for History Day, green and gold for St. Patrick's...). Winter keeps the school's colours.
  Turn this off with **Theme colours** (`DASHBOARD_HOLIDAY_COLOURS=no`); any of the five colour
  settings you have set still wins over a theme's colours. On the **last school day before a break**
  (February break, spring break, winter break, summer) it shows fireworks, keeping the season's
  lights. A break is when the next school day is 5 or more days away, going by the "No school"
  days in the sheet or calendar (so a normal or long weekend doesn't count). Turn that off by
  unticking it in **Automatic decorations** (spring and autumn, which last for weeks, too). `lights` and `snow` show the winter lights or the snow alone:
  on a Pi 3, if videos start to stutter, use `lights`.

### April Fools' Day

On April 1 (`aprilfools` in the table above, or pick it under **Decorations** to see it now):

- **Ducks** fly across the dashboard and the This Day in History slide, flapping and bobbing.
  Turn them off with **April Fools': ducks** (`DASHBOARD_DUCKS=no`).
- **A pop-in picture:** every few minutes (`DASHBOARD_PEEK_MINUTES`, 5) a picture slides up from the
  bottom right corner with a caption (`DASHBOARD_PEEK_CAPTION`, "Surprise!"), stays for a moment
  and drops back. Upload the picture under **April Fools' pop-in picture** on the settings page
  (a pet, a mascot, a good sport on the staff). Turn it off with **April Fools': pop-in picture**
  (`DASHBOARD_PEEK=no`).

With both off, April 1 gets the usual spring decorations.

### Colours

The dashboard uses the school's colours by default (`DASHBOARD_THEME=hudson`): a red header with
a gold line, gold headings and times, and charcoal boxes. `navy` is the earlier blue look. On the
settings page, under **Dashboard**, five colour pickers change one part each (background, header,
boxes, text, highlight) on top of the theme; **Use the theme's** puts a part back. The green
"between classes" box and the small EVENT / CLUB / SPORTS labels keep their own colours.

### The schedule sheet

Make one Google Sheet (or several, e.g. one the music department keeps and one the office keeps)
with tabs named **Bells**, **Lessons**, **Clubs**, **Sports**, **Events**. Any you don't need can be
left out: if events and games are in Google Calendar, leave out Sports and Events and see
"Events and sports from Google Calendar" below.

The easiest start: upload `dashboard-template.xlsx` to Google Drive, open it, and click
**File > Save as Google Sheets**. Use that new copy: the Pi can only read a real Google Sheet,
not the uploaded `.xlsx` file. It is filled in with examples to replace.

The first row of each tab holds the column names. Their order doesn't matter, and similar names
work (`Student`/`Name`, `Room`/`Location`, ...):

| Tab | Columns | Notes |
|---|---|---|
| Bells | Period, Start, End | The same every day. `Lunch`, `Advisory` etc. can be periods too |
| Lessons | Day, Period, Time, Student, Instrument, Teacher, Room | Day: `Wed`, `Mon/Wed`, `MWF`, `TR`, `Daily`, or a date. After-school lessons: leave Period empty and put the time in Time, e.g. `3:15 PM - 3:45 PM` |
| Clubs | Day, Period *or* Time, Club, Room, Advisor | Time can be `3:00` or `3:00-4:30` |
| Sports | Date, Time, Team, Opponent, Location | Opponent `@ St. Mark's` for away games |
| Events | Date, Start, End, Event, Location | No time = all day. An event called "No School ..." makes it a day off |

Times work as `9:40 AM`, `9:40` or `13:45` (1:00 to 6:59 with no AM/PM is taken as PM). Dates as
`12/9/2026`, `12/9` or `Dec 9`. Students are shown as "Maya R." (`DASHBOARD_NAMES`), and
"Okafor, Ada" is turned round. Changes in the sheet show up within `DASHBOARD_FETCH_MINUTES`.
If the network or Google is down, the last copy is used.

### Departments keep their own sheets

The Pi can read several sheets and puts them together on the screen; nothing is copied from
one sheet to another. So each department can keep its own sheet, and no one has to edit (or even
see) anyone else's. A layout that works:

```
PiDisplay/                    (in your own My Drive)
  lobbypi/Lobby Display       Bells (+ anything only you manage)    just you
  departments/Music Lessons   Lessons tab                           + the music teacher, as Editor
  requests/Display Requests   the request form and its answers      just you
```

- Share **each sheet on its own**, never the folders: the music teacher sees only Music Lessons.
- Share every sheet the Pi reads with the service account as **Viewer**, and put all their links
  in **Dashboard sheets** on the settings page (one per line).
- A different Pi (e.g. a gym screen) gets its own folder and sheet; department sheets can be
  shared by several Pis.
- Don't put the same tab in two sheets (e.g. Lessons in both), or it shows twice.

### Requests from anyone, approved by you

For one-off things ("bake sale in the lobby on Friday"), make a Google Form instead of giving
people a sheet:

1. In `PiDisplay/requests`, make a Google Form "Display request" with these questions: **Event**
   (short answer), **Date** (date), **Start time** and **End time** (time), **Location** and
   **Details** (short answer). Under **Settings**, tick "Collect email addresses" if you want
   to know who asked.
2. On the form's **Responses** tab, click **Link to Sheets** to make the answers sheet.
3. In that sheet, add a column **Approved** at the end, and make it checkboxes
   (**Insert > Checkbox**, for the whole column).
4. Share the answers sheet with the service account (Viewer) and add its link to **Dashboard
   sheets**.

Its tab ("Form Responses 1") is read as Events. **Only rows with Approved ticked are shown**, so
nothing reaches the screen until you've looked at it. The Timestamp and Email columns are
ignored. An Approved column works the same way in any tab, e.g. a department's Events.

### Letting the Pi read the sheet (once)

The Pi reads the sheet with a Google "service account": a robot account that can only see sheets
shared with it. No one's password is stored on the Pi.

1. Go to <https://console.cloud.google.com/>, signed in with your school Google account, and create
   a project (e.g. "AV Display").
2. **APIs & Services > Library**: search for **Google Sheets API** and click **Enable** (and the
   **Google Drive API** too, for the Google Drive folder).
3. **APIs & Services > Credentials > Create credentials > Service account**. Give it a name
   (e.g. "av-display"), and click **Done** (no roles needed).
4. Click the new service account, then **Keys > Add key > Create new key > JSON**. A `.json` file
   downloads. Note the account's email (like `av-display@your-project.iam.gserviceaccount.com`).
5. Copy the file to the Pi (e.g. with a USB stick) and put it in place:

   ```bash
   sudo cp av-display-key.json /etc/av-display-google.json
   ```

   ```bash
   sudo chmod 600 /etc/av-display-google.json
   ```

6. In the Google Sheet, click **Share**, paste the service account's email, choose **Viewer**,
   untick "Notify", and share. (If Google Workspace says it can't share outside the school, a
   Workspace admin has to allow sharing with that address, or put the project in the school's
   Google Cloud organization.)
7. Copy the sheet's link from the browser into `/etc/av-display.conf`:

   ```
   DASHBOARD_SHEETS="https://docs.google.com/spreadsheets/d/1AbC...xyz/edit"
   ```

   Several sheets: put them all inside the quotes, separated by spaces.
8. Check it, then restart:

   ```bash
   sudo av-display --dashboard
   ```

   ```bash
   sudo systemctl restart av-display
   ```

`sudo av-display --dashboard` lists the tabs and rows it found, or says what is wrong
(e.g. "is it shared with av-display@...?").

### Events and sports from Google Calendar

If events and games are already kept in Google Calendar, the dashboard can read them from there
instead of the Events and Sports tabs (or as well as them). It reads the next two weeks, including
repeating events, every `DASHBOARD_FETCH_MINUTES`. It uses the same service account as the sheet,
so do the steps above first (you can skip sharing a sheet if you only use calendars).

1. In the Cloud project from step 1 above: **APIs & Services > Library**, search for
   **Google Calendar API** and click **Enable**.
2. In Google Calendar, for each calendar: hover over it in the left list, click the three dots,
   then **Settings and sharing**.
   - Under **Share with specific people or groups**, click **Add people and groups**, paste the
     service account's email, and choose **See all event details**.
   - Further down, under **Integrate calendar**, copy the **Calendar ID**
     (like `abc123...@group.calendar.google.com`, or an email address for a person's calendar).
3. Put the IDs in `/etc/av-display.conf`, separated by spaces. Put `sports:` in front of a
   calendar of games so they get the green "Sports" label (a calendar whose name contains
   "Sports" or "Athletics" is picked up anyway):

   ```
   DASHBOARD_CALENDARS="events@yourschool.org sports:abc123@group.calendar.google.com"
   ```

4. Check with `sudo av-display --dashboard`, then `sudo systemctl restart av-display`.

What shows up:
- **Events with a time** appear on the "Today" list at that time. **All-day events** show as
  "All day", and one that runs over several days shows on each of them.
- **An all-day event called "No School ...", "... Holiday", "... Break" or "School Closed"**
  makes that day a day off: no lessons or weekly clubs, and the screen says when school is back.
- The event's title and location are shown. Descriptions are not.
- Private events, and calendars shared as "free/busy" only, are skipped (they have no title).

If Google says the calendar can't be shared outside the school, a Workspace admin needs to allow
sharing calendars externally (Admin console > Apps > Google Workspace > Calendar > Sharing
settings), at least for that calendar's owner. The Pi's clock and time zone must be right as well
(they are if the bell times are right).

## This Day in History (Pi 3 B+, 4, 5)

A slide with ten things that happened on today's date, shown once each time round the
slideshow (halfway through). It uses the dashboard's colours, and on holidays its theme too:
the same lights and falling snow, hearts, leaves and so on. It works with or without the
dashboard. Turn it off with **Show the "This Day in History" slide** on the settings page
(`THISDAY=no`).

The entries come from two places:

- **The school's own list**, `thisday.csv`: one row per entry, with the columns `Date` (like
  `12-11`), `Year`, `Kind` and `Text`. Add your own (school milestones, alumni, local history),
  or delete any you don't want, then run `sudo ./install.sh` again.
- **Wikipedia's "On this day"** (up to half of them), read once a day. Entries about anything
  sexual, massacres, terror attacks, murders and the like are left out. Disasters and wars stay
  in (they're history), but without the gruesome details: a death toll at the end of an entry
  ("..., killing all 256 people on board") is cut off, and an entry that can't lose it is skipped.
  The lighter entries come first (inventions, firsts, space, sport, music, animals, records),
  then plain history, with wars, politics and disasters last. Long entries are cut to the key
  point (the first sentence, without the explanations at the end), since nobody reads a
  paragraph while walking past. Turn this off with **Add entries from Wikipedia** (`THISDAY_WIKIPEDIA=no`)
  to show only the school's list.

**On April 1** the slide shows made-up, silly entries instead ("Someone accidentally prints out the
whole Internet. It fills 14 school buses."), 10 of the 16 `aprilfools` rows in `thisday.csv`, a different
mix each year. "April Fools' Day!" is shown next to the date and the footer says none of it
happened. Turn this off with **April Fools' Day entries** (`THISDAY_APRIL_FOOLS=no`).

`sudo av-display --thisday` lists today's entries, and anything that was filtered out.

The dashboard and this slide use the school website's fonts, Alike and Inter (in `fonts/`, free
under the SIL Open Font License), so they look right without the internet.

## Settings page (in a web browser)

Instead of editing the settings file, anyone on the school network can open the Pi's settings
page in a browser: **http://&lt;the Pi's address&gt;/**, for example `http://192.168.1.50/`, or
`http://lobby-pi.local/` using the Pi's name. The installer prints the address at the end, and
`hostname -I` on the Pi shows it.

The page has every setting below with an explanation, and buttons to:
- **Save and restart the slideshow.** The screen goes dark for a few seconds while it restarts.
- **Test the dashboard sheets and calendars** (the same as `sudo av-display --dashboard`).
- **Copy the network folder now.**
- **Upload the Google key**, and see the email address to share sheets and calendars with.
- See **the dashboard as it is right now**, and the slideshow's **log**.
- **Add photos and videos** (the "Photos and videos" tab): drag files onto the page, or choose
  them, and delete them again. Handy for anyone who can't reach the network folder.

Files added on the page are kept on the Pi (in `/var/lib/av-display/uploads`) and shown
**along with** the network folder, or the folder on the Pi if there is no network folder.
Everything is mixed together in name order, so `01-...`, `02-...` numbering works across both.
The network folder's copying never touches them. A plugged-in USB stick still replaces
everything, as before. On a Pi 1 B+, videos still need to be converted first (see below).

It runs alongside the slideshow without slowing it down, and changes the same
`/etc/av-display.conf` file, so editing with nano still works too.

It needs a password. The installer asks for one. To change it, use the page itself, or on the Pi:

```bash
sudo av-display --web-password
```

The page uses plain `http://` (not https), like most printers' and projectors' setup pages, so
only use it on the school's own network. To turn it off:

```bash
sudo systemctl disable --now av-display-web
```

## Settings

Change them on the settings page (above), or edit with `sudo nano /etc/av-display.conf` and then
run `sudo systemctl restart av-display`:

| Setting | Default | |
|---|---|---|
| `MEDIA_DIR` | `/home/pi/media` | Folder to show |
| `IMAGE_SECONDS` | `10` | Seconds per photo (videos play to the end) |
| `SHUFFLE` | `no` | `yes` for random order |
| `AUDIO` | `hdmi` | Video sound with omxplayer: `hdmi`, `local` (headphone jack), `both` |
| `USE_USB` | `yes` | Show a plugged-in USB stick instead |
| `USB_FOLDER` | `slideshow` | Folder on the stick (the whole stick if it isn't there) |
| `PDF_MAX_PAGES` | `20` | At most this many pages of each PDF are shown |
| `USB_DASHBOARD` | `no` | `no` = a stick is shown on its own; `yes` = the dashboard and history slide still come round |
| `NETWORK_SHARE` | *(empty)* | Network folder, e.g. `"//server/share/folder"`; empty = off |
| `NETWORK_USER`, `NETWORK_PASSWORD` | *(empty)* | Account for the share; empty user = guest |
| `NETWORK_DOMAIN` | *(empty)* | Windows domain, if needed |
| `NETWORK_OPTIONS` | *(empty)* | Extra mount options, e.g. `vers=2.0` for an old NAS |
| `NETWORK_SYNC_MINUTES` | `2` | How often to check the share for changes |
| `DRIVE_FOLDER` | *(empty)* | A Google Drive folder's link, shown with the rest; empty = off |
| `DRIVE_SYNC_MINUTES` | `2` | How often to check the Drive folder for changes |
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
| `DASHBOARD` | `yes` | The "Today" dashboard slide (Pi 3 B+, 4, 5) |
| `DASHBOARD_TITLE` | `"The Hudson School"` | Name at the top of the dashboard |
| `DASHBOARD_LOGO` | `/var/lib/av-display/logo.png` | The logo (uploaded on the settings page) |
| `DASHBOARD_DECORATIONS` | `auto` | `auto` (by the date and events), `winter`, `valentine`, `science`, `stpatrick`, `piday`, `spring`, `fireworks`, `history`, `autumn`, `none`, `lights`, `snow` |
| `DASHBOARD_BREAK_FIREWORKS`, `DASHBOARD_SEASONS` | `yes` | Older switches, now in `DASHBOARD_AUTO_THEMES` (`no` still turns them off) |
| `DASHBOARD_AUTO_THEMES` | *(all)* | With `auto`: which decorations come on by themselves: `winter`, `valentine`, `stpatrick`, `piday`, `spring`, `aprilfools`, `july4`, `constitution`, `autumn`, `events`, `breaks` |
| `DASHBOARD_THEME_DATES` | *(empty)* | With `auto`: the school's own dates, e.g. `12/17=history, 10/26-10/30=autumn` |
| `DASHBOARD_EVENT_THEMES` | `history day=history, ...` | With `auto`: events that bring a theme for their day |
| `DASHBOARD_HOLIDAY_COLOURS` | `yes` | The theme also changes the header and highlight colours |
| `DASHBOARD_DUCKS` | `yes` | April Fools' Day: ducks fly across |
| `DASHBOARD_PEEK` | `yes` | April Fools' Day: the uploaded picture pops up from the corner now and then |
| `DASHBOARD_PEEK_CAPTION` | `Surprise!` | The words next to that picture |
| `DASHBOARD_PEEK_MINUTES` | `5` | About how often it pops up |
| `DASHBOARD_THEME` | `hudson` | Colours: `hudson` (red, gold, black) or `navy` (blue) |
| `DASHBOARD_BACKGROUND`, `_HEADER`, `_CARDS`, `_TEXT`, `_HIGHLIGHT` | *(empty)* | A colour like `#9E1B2C` for that part instead of the theme's |
| `DASHBOARD_SHEETS` | *(empty)* | Google Sheet link(s) with the schedule; empty = clock and weather only |
| `DASHBOARD_CALENDARS` | *(empty)* | Google Calendar IDs with events and games; `sports:` in front of a calendar of games |
| `GOOGLE_KEY_FILE` | `/etc/av-display-google.json` | Service account key for reading the sheets |
| `DASHBOARD_EVERY` | `4` | Show the dashboard after every this many photos/videos |
| `DASHBOARD_BETWEEN_PERIODS` | `yes` | Only the dashboard between classes |
| `DASHBOARD_BETWEEN_TITLE` | `Head to class` | The heading between classes, next to the countdown to the bell |
| `DASHBOARD_BETWEEN_COLOUR` | (empty) | The "Head to class" box and countdown colour, like `#8EF0B0`; empty = match the theme's highlight colour |
| `DASHBOARD_COUNTDOWN` | `yes` | Count down to the bell between classes and before the first (no = just the time) |
| `DASHBOARD_HURRY_SECONDS` | `60` | The countdown turns red and flashes for this many seconds before the bell (0 = never) |
| `DASHBOARD_NAMES` | `initial` | Students as `initial` (Maya R.), `first` (Maya) or `full` |
| `DASHBOARD_FETCH_MINUTES` | `5` | How often the sheets are read |
| `DASHBOARD_SCROLL` | `yes` | Lists too long for their box scroll slowly; `no` = they end in "+ 3 more" |
| `DASHBOARD_UPCOMING_DAYS` | `7` | The events box also lists this many days ahead; `0` = today only |
| `DASHBOARD_EMPTY_SLIDE` | `lessons` | A box with nothing to list shows a photo: `lessons`, `events`, `both` or `no` |
| `DASHBOARD_EMPTY_PICK` | `rotate` | `rotate` = the slideshow's photos, in name order, every 2 minutes; `fixed` = the picture uploaded on the settings page |
| `THISDAY` | `yes` | Show the "This Day in History" slide once each time round |
| `THISDAY_WIKIPEDIA` | `yes` | Add entries from Wikipedia to the school's own list (filtered) |
| `THISDAY_APRIL_FOOLS` | `yes` | On April 1, made-up silly entries instead (clearly marked) |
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

If `git pull` says **detected dubious ownership in repository**, the folder belongs to another
account (it was downloaded with `sudo git clone`). Give it back to yourself, then update as usual:
`sudo chown -R "$USER": ~/pidisplay`

## Files

- `av-display.sh`: the slideshow (installed as `/usr/local/bin/av-display`)
- `av-display.conf`: settings (installed as `/etc/av-display.conf`)
- `av-display.service`: starts it at power-on on the TV screen
- `infobar.lua`: the date/time/weather strip (installed in `/usr/local/lib/av-display/`)
- `weather.py`: gets the weather for the strip and the dashboard (installed in `/usr/local/lib/av-display/`)
- `dashboard.py`: builds the dashboard from the sheets (installed in `/usr/local/lib/av-display/`)
- `drive.py`: copies the Google Drive folder to `/var/lib/av-display/drive`
- `thisday.py`, `thisday.csv`: the "This Day in History" slide, and the school's own list of entries
- `fonts/`: the school website's fonts (Alike, Inter) for the dashboard and that slide
- `dashboard-template.xlsx`: a starter schedule to upload to Google Sheets
- `dashboard-sample/`: the same examples as `.csv` files
- `web.py`, `av-display-web.service`: the settings page (port 80)
- `logo.png`: the school's logo, put on the dashboard by the installer (a logo uploaded on the
  settings page replaces it)
- `install.sh`: installs all of the above and the Pi settings
