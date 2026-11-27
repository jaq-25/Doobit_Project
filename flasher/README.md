# Doobit firmware installer

*Styled to match the Doobit designer (/app); the header links to it (`DOOBIT_APP_URL`, default `https://led.thedoobitproject.com/app/`). Publishes one firmware: Doobit V2.*

A small Flask + Jinja2 website that installs Doobit firmware from the browser over USB
(Chrome / Edge, Web Serial, via a vendored copy of [ESP Web Tools](https://github.com/esphome/esp-web-tools)).
It runs on the Pi next to the score server, on its own port, user and folder.

```
Browser (Chrome/Edge) --https--> Cloudflare --tunnel--> 127.0.0.1:8001  doobit-flasher  (this site)
                                                        127.0.0.1:8000  doobit          (score API, untouched)
```

No accounts, no database, no cookies, no analytics. The site serves the page, one manifest per published firmware, and the
firmware files listed in `firmware/catalog.json`. Nothing else.

---

## Where each command runs

Every command in this file is tagged with one of these three places. If a block says **[LAPTOP]**, type it in
PowerShell on your Windows laptop; if it says **[PI]**, type it in the SSH session on the Pi. Never mix them.

| Tag | Machine | Terminal | How you know you're in it |
|---|---|---|---|
| **[IDE]** | Laptop | Arduino IDE (clicking, no typing) | |
| **[LAPTOP]** | Laptop | PowerShell, opened **inside the unpacked `doobit-flasher` folder** | prompt looks like `PS C:\...\doobit-flasher>` |
| **[PI]** | Raspberry Pi | PowerShell **after** you run `ssh ...` (it becomes the Pi's shell) | prompt looks like `jjones@RaspPi4GB:~ $` |
| **[BROWSER]** | Laptop | Chrome / Edge | |

Open PowerShell in the folder: unzip `doobit-flasher-source.zip`, open the `doobit-flasher` folder in File
Explorer, click the address bar, type `powershell`, press Enter.

PowerShell tip: a command must be on **one line**. (Splitting a long one over several lines needs a backtick `` ` ``
at the end of each line, not `^`, which only works in the old `cmd` terminal.) The examples below are one line each.

---

## Part 1: Compile the firmware  **[IDE]**

There is one standard build now: **Doobit V2** (`doobit_firmware_v2.ino`). It has no sport or canvas baked in; the server
decides what each board shows, and the owner changes that on the website. So this part happens once per firmware release.

1. Open `doobit_firmware_v2.ino`. Leave `API_BASE` as `https://led.thedoobitproject.com`, `VERIFY_TLS 1`, `USE_CA_BUNDLE 1`.
   Libraries: Adafruit GFX, Adafruit NeoMatrix, Adafruit NeoPixel, ArduinoJson 7.x, WiFiManager (tzapu).
2. Board settings: the same ones you use for your dev board (the Waveshare ESP32-S3-Matrix has **4 MB flash**), and
   * **USB CDC On Boot: Enabled** (needed for the serial monitor),
   * **USB Mode: Hardware CDC and JTAG** (recommended: lets the browser reset the board into install mode itself).
3. **Sketch > Export Compiled Binary.** Wait for "Done". Open the `build\esp32.esp32.esp32s3\` folder next to your sketch; you
   need `doobit_firmware_v2.ino.bootloader.bin`, `.partitions.bin` and `.ino.bin` from it. The Arduino IDE does not write a
   single combined file, so Part 2 builds it.

## Part 2: Combine them into one file with esptool  **[LAPTOP]**

**Why:** the website writes ONE file to the board starting at address 0. The IDE gives you four pieces that belong at
four different addresses. esptool's `merge-bin` glues them into one file, padding the gaps, so the browser can write
it in a single pass.

### The addresses (ESP32-S3, 4 MB flash)

Waveshare's product page lists no flash addresses (only "ESP32-S3FH4R2, 4 MB flash, 2 MB PSRAM"). These come from
Espressif's layout for the ESP32-S3, which Arduino-ESP32 uses for the default partition schemes:

| Address | Piece | File |
|---|---|---|
| `0x0` | bootloader (on the S3 it is at 0x0; the original ESP32 uses 0x1000, so do not copy ESP32 tutorials) | `*.ino.bootloader.bin` |
| `0x8000` | partition table | `*.ino.partitions.bin` |
| `0xE000` | "boot_app0" (tells the bootloader which app slot to start) | `boot_app0.bin` (from the Arduino core, see below) |
| `0x10000` | your program | `*.ino.bin` |

If you chose a custom partition scheme in the IDE, the program may live elsewhere. `manage_firmware.py add` (Part 3)
reads the finished file and refuses it if the program isn't where the partition table says, so a wrong address is
caught on your desk, not on a customer's.

### Steps

1. Install esptool once: `py -m pip install esptool`   (this guide uses esptool 5.x, where the command is `merge-bin`;
   on esptool 4.x it is `merge_bin` and the flags use underscores, e.g. `--flash_mode`).
2. Find `boot_app0.bin`. It ships inside the ESP32 core, not in your build folder. List the installed core versions:

   ```
   dir "$env:LOCALAPPDATA\Arduino15\packages\esp32\hardware\esp32"
   ```
   You will see one folder named like `3.1.0`. Your file is
   `$env:LOCALAPPDATA\Arduino15\packages\esp32\hardware\esp32\<that version>\tools\partitions\boot_app0.bin`.
3. Move into the build folder, then merge. Replace `<VERSION>`; this is one line:

   ```
   cd "C:\path\to\doobit_firmware\build\esp32.esp32.esp32s3"
   py -m esptool --chip esp32s3 merge-bin -o "$env:USERPROFILE\Downloads\doobit_v2_1.merged.bin" --flash-mode keep --flash-freq keep --flash-size keep 0x0 doobit_firmware_v2.ino.bootloader.bin 0x8000 doobit_firmware_v2.ino.partitions.bin 0xe000 "$env:LOCALAPPDATA\Arduino15\packages\esp32\hardware\esp32\<VERSION>\tools\partitions\boot_app0.bin" 0x10000 doobit_firmware_v2.ino.bin
   ```
   `--flash-mode/-freq/-size keep` means "leave the flash settings exactly as the Arduino build chose them from your
   board menu", so you never have to retype them.

   Success looks like: `Wrote 0x... bytes to file '...doobit_v2_1.merged.bin', ready to flash to offset 0x0.`
You now have `doobit_v2_1.merged.bin` in your Downloads folder. Nothing has touched the website yet.

## Part 3: Add them to the site folder  **[LAPTOP]**

**Where:** the same PowerShell, but first `cd` back into the unpacked `doobit-flasher` folder (the one containing
`app.py` and `deploy_flasher.sh`). Python 3 is all you need; nothing to install.

**What `manage_firmware.py add` does:** it opens your merged file and checks it is a complete ESP32-S3 image (right chip,
partition table present, program where the table says), then **copies it into the `firmware\` folder** as
`doobit-<id>-<version>.bin` and records its fingerprint (SHA-256) in `firmware\catalog.json`. That catalogue is the
only thing the website offers. A wrong or damaged file is refused here.

The pieces of the command:

| Piece | Meaning |
|---|---|
| `py tools\manage_firmware.py add <file>` | publish this merged file |
| `--id afl` | short name used in the page's web address (`/manifest/afl.json`); lowercase, no spaces |
| `--label AFL` | the text on the button ("Install **AFL** on my Doobit") |
| `--description "..."` | the grey line under the button |
| `--version 1.0.0` | shown on the page; **use a new number each release** |

Run these (each on one line), changing the path to where Part 2 saved the file:

```
py tools\manage_firmware.py add "$env:USERPROFILE\Downloads\doobit_v2_1.merged.bin" --id v2 --label "Doobit V2" --description "The standard Doobit firmware: sports, shared canvases and everything on the website" --version 2.1.0
py tools\manage_firmware.py list
```

Expected: `published Doobit V2 2.1.0: doobit-v2-2.1.0.bin` (with a size and fingerprint), then `list` prints one line. If `add` prints
`cannot be published` with a reason, nothing was changed: re-check Part 2. The AFL and NBA builds were removed from the catalogue
when V2 became the standard (`remove afl`, `remove nba`).

Other commands: `list` (show what's published), `check` (re-verify every file), `remove <id>` (stop offering a firmware).
Re-adding an `--id` replaces that firmware.

## Part 4: Build the release zip  **[LAPTOP]**

Same folder, same PowerShell:

```
py tools\make_release.py
```

This packs the site **plus the firmware you just added** into `dist\doobit-flasher.zip` (it refuses to build if the
firmware check fails) and prints a SHA-256. Copy that hash somewhere: you compare it on the Pi in Part 5.

## Part 5: Deploy to the Pi

Five small steps, in this order. Watch which machine each is on.

**5a. Copy two files to the Pi  [LAPTOP]**: still in the `doobit-flasher` folder:

```
scp dist\doobit-flasher.zip deploy_flasher.sh jjones@192.168.88.34:~/
```
Copies both files into the Pi's home folder. (Enter the Pi password if asked.)

**5b. Log in to the Pi  [LAPTOP -> becomes PI]**:

```
ssh jjones@192.168.88.34
```
From now on this window is the Pi. The prompt changes to `jjones@RaspPi4GB:~ $`. Everything until 5e is typed here.

**5c. Check the zip arrived intact  [PI]**:

```
sha256sum doobit-flasher.zip
```
The hash must equal the one `make_release.py` printed. If not, repeat 5a.

**5d. Run the deploy  [PI]**:

```
chmod +x deploy_flasher.sh
./deploy_flasher.sh
```
It prints WHY / PASS / FAIL for each phase and stops at the first problem. A bad release undoes itself, and the
score server is never touched. On a first deploy it ends with a yellow **WARN** that `flash.thedoobitproject.com`
doesn't resolve: that is expected, go to 5e.

**5e. Add the DNS record (first deploy only)  [BROWSER]**: Cloudflare dashboard > your domain > DNS > Add record:
Type `CNAME`, Name `flash`, Target `<tunnel-id>.cfargotunnel.com` (the script prints the exact target), Proxy ON (orange cloud).

**5f. Confirm, then leave the Pi  [PI]**:

```
./deploy_flasher.sh --only verify
exit
```
`verify` re-runs the checks through Cloudflare. `exit` returns the window to your laptop (`PS C:\...>`).

**5g. Try it  [BROWSER]**: open `https://flash.thedoobitproject.com` in Chrome or Edge on the laptop and install onto
your dev Doobit.

Phases are `preflight, stage, swap, restart, tunnel, verify` (`./deploy_flasher.sh --list`, `--only <phase>`,
`--from <phase>`). To undo a release on the Pi: `./deploy_flasher.sh --rollback`.

### Releasing again later (new firmware or new site code)
Parts 1 to 4 on the laptop, then 5a to 5d (5e is first-time only). Use a new `--version` each time. The firmware ships
inside the zip, so a release and its rollback always match.

---

## Checks  (any machine with Python 3)

* `python -m unittest discover -s tests -t .` unit tests (the Pi runs them during deploy).
* `python tools/check_site.py https://flash.thedoobitproject.com` black-box checks of a live site, including downloading
  every firmware and comparing its hash with the one on the page.
* `python tools/manage_firmware.py check` verifies every published image.

## Security notes

* Everything the page runs comes from this origin: ESP Web Tools is vendored (`static/vendor/esp-web-tools/VENDOR.txt`),
  CSP is `default-src 'none'; script-src 'self'`, no inline scripts. Supply-chain risk is therefore the zip you build.
* Only names listed in the catalogue are served from `firmware/`; each file is re-hashed at start-up and a mismatch removes it.
* Add a Cloudflare rate-limit rule for the hostname (the Pi serves ~1.4 MB per install).
* Cloudflare may inject its Web Analytics script; the CSP blocks it. Turn it off for this hostname if `check_site` warns.

## Known limits

* Installing erases the board's saved Wi-Fi (the merged file overwrites that area with blanks): users go through the
  `Doobit-Setup-XXXX` portal again (password = the colour code on the board). The page says so.
* V2 already fixed both: the setup network password is random per board (a colour code on the LEDs, never printed) and TLS
  is verified against the ESP32 CA bundle.
* Only desktop Chrome/Edge can flash. Firefox, Safari and phones show a warning instead.
