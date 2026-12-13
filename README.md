# PowerSpec Laser v0.1

Standalone XYZ commissioning firmware for the PowerSpec Ultra / Inventor V0.4, STM32F407ZGT6, 8 MHz HSE, 1 MiB flash, direct SWD at 0x08000000. USB CDC uses PA11/PA12. The binary replaces the installed printer firmware. Keep your original firmware and config available for restoration. This layout requires a board already set up for direct SWD without a bootloader.

This milestone has no laser or spindle output. Keep the laser and heaters disconnected and the bed empty. The printer display stays blank. The default 7 W blue head and future head changes belong in the Pi controller profile.

## Build

On Debian or Raspberry Pi OS install make, gcc-arm-none-eabi, binutils-arm-none-eabi and libnewlib-arm-none-eabi. From the repository root run:

    make -j4

Output is build/powerspec-v0.1.bin. The linker reserves flash sector 1 for grblHAL settings. Flashing the complete binary replaces those settings. The build uses vendored sources and requires no submodule downloads.

## Bench procedure

1. With power off, center all three axes away from stops. Disconnect the laser and heater loads. Make sure the local power cutoff is within reach. Stop any host service that could claim the new USB device.
2. Confirm the device and flash layout match the above. With ST-Link connected over SWD, use the commands below from the release directory. The first command reads the installed flash. Choose a fresh filename and confirm a successful 1048576-byte read before writing.

       st-flash read original-f407.bin 0x08000000 0x100000
       st-flash --reset write powerspec-v0.1.bin 0x08000000

3. Connect to the new USB CDC port with a serial terminal at 115200. Send $I and $$ and verify the PowerSpec board name and axis values. If USB never appears, check motor supply and digipot acknowledgments. Startup retries once per second before USB initialization if current setup fails.
4. Send ? with all switches released, then while pressing each switch individually. Expect no XYZ in Pn at rest, then Pn:X, Pn:Y and Pn:Z respectively. Stop if those readings differ. Homing and hard/soft limits start disabled. Each axis has only one physical switch.
5. From mid-travel, send one jog at a time. Wait for Idle via ? after each and check actual direction. Ctrl-X resets motion. Cut power for unexpected movement.

       $J=G91 G21 X1 F60
       $J=G91 G21 X-1 F60
       $J=G91 G21 Y1 F60
       $J=G91 G21 Y-1 F60
       $J=G91 G21 Z1 F30
       $J=G91 G21 Z-1 F30

   Positive X/Y should approach their switches. Negative Z should approach the bed home switch. Check measured travel before homing. The switch locations and travel below assume original hardware. Check clearance again with a new carriage.
6. Only after these checks, enable homing with $22=3 (enable plus single-axis commands) and verify $23=4. Test $HX, $HY and $HZ individually with clearance for the bed, then $H. Verify repeatability and actual travel before enabling soft limits with $20=1. Rehome after reset before relying on coordinates.

## Port details

|Axis|Step|Dir|Enable low|Switch low|Home|Steps/mm|Travel mm|MCP4018 SDA / wiper|
|---|---|---|---|---|---|---|---|---|
|X|PB4|PB3|PB6|PF3|max|94.11765|200|PB5 / 96|
|Y|PB8|PB7|PE0|PF2|max|94.11765|148|PB9 / 96|
|Z|PE6|PE5|PF4|PE4|min|400|150|PF0 / 42|

Derived from the December 9 running configuration with 200 full steps per turn and 16 microsteps. PF12 is the shared clock. grblHAL sets the direction bit on negative moves, matching the inverted Klipper direction pins. Initial rates are limited to 600/600/120 mm per minute. Board assignments live in boards/my_machine_map.h, startup in Src/powerspec.c and defaults in powerspec.h.

Based on grblHAL/STM32F4xx 4a34edc6f0f370c4986163276cd6ac52bb892c1c and grblHAL/core ed377feb8f359de214d093a75f0f84a84b86cc8e. See COPYING and bundled component licenses. Hardware acceptance is pending.

## v0.2 Raspberry Pi motion service

The Pi runs a local Python 3.10+ service over USB CDC with a command-line client.
Use the v0.1 motion firmware. Keep laser power disconnected during commissioning.
Stop other serial senders before starting the service. The service sends an
identity query on connection and only accepts motion for the v0.1 PowerSpec board.

From the project root on Raspberry Pi OS, with one serial device under /dev/serial/by-id:

    sudo ./controller/install.sh
    powerspec status
    powerspec settings

With multiple devices, pass the specific /dev/serial/by-id/... path or /dev/ttyACM0
to the installer. A stable by-id path is preferable across reconnects. The selection
is stored in /etc/default/powerspec. The client requires dialout membership or sudo.
Use journalctl -u powerspec -f for connection diagnostics. Stop the service with
sudo systemctl stop powerspec before using another serial terminal.

### Motion checks

Follow the v0.1 bench checks above. The status command reports pins such as X,
Y or Z for the pressed switches. Wait for Idle and verify clearance before each jog.

    powerspec jog X 1 60
    powerspec jog X -1 60

Jogs are relative, single-axis, in mm and mm/min. The accepted response means the
firmware acknowledged the command. Check status for completion. Use powerspec
cancel for a jog, hold for feed hold, resume after Hold:0, or reset for a controller
soft reset. Realtime responses confirm transmission only. A software command
cannot replace a physical power cutoff.

Homing requires commissioning and enabling homing as described above.
Use powerspec home X for one axis or powerspec home for all. The service leaves
firmware settings under operator control. A failed connection can leave the
machine moving. Check the machine before retrying a lost command. The service
reconnects and checks identity again without replaying commands.

### Qt client protocol

Connect QLocalSocket to /run/powerspec/control.sock. Send one UTF-8 JSON array
of strings followed by LF per connection. Read one JSON object ending in LF,
then close. Examples include ["status"], ["settings"], ["jog","X","1","60"],
["home","Z"], ["cancel"], ["hold"], ["resume"] and ["reset"].
Status is cached at 4 Hz. Check connected and state before using coordinates.
MPos and WPos are separate fields, present according to the firmware report.
The last alarm or message is retained as event. Command failures return
{"ok":false,"error":"..."}. One acknowledged command can be pending at a time.
Use a separate connection for realtime commands during homing.

Run python3 controller/test_controller.py on Linux for a hardware-free serial
and socket integration test. It uses temporary paths and pseudo-terminals.

## v0.3 Qt machine controls

Run these commands from the repository root in a graphical session on the Pi
with the v0.2 service installed. The installer uses apt and CMake on Debian
Bookworm or newer. Run as a regular user with sudo and dialout access.

    ./ui/install.sh
    powerspec-ui

For a local build with dependencies installed:

    cmake -S ui -B build/ui
    cmake --build build/ui -j2
    ./build/ui/powerspec-ui

The app connects to /run/powerspec/control.sock on the same machine. Use a
Qt-capable display at least 480 by 320 logical pixels. Direct rendering to
the printer's original LCD requires a separate display bridge.

Check the state and endstops before jogging. Each tap requests one relative
move at the selected mm/min. The three speed presets apply to all axes.
Home opens an axis selector. Choosing an axis or All sends the homing command
immediately. Complete the v0.1 homing checks first. Reset sends a controller
soft reset. Closing the app leaves the independent motion service running.

## v0.4 G-code preview

Run ./ui/install.sh from the project root to rebuild the Qt app. Select Preview
and Import G-code, or launch with a local path such as powerspec-ui design.nc.
Use Machine to return to the jog controls. Import works offline. The viewer
never submits a job to the controller.

The grid represents 200 × 148 mm at 10 mm intervals with a lower-left work
origin. The starting position is assumed to be X0 Y0. Dashed lines are rapid
travel, teal indicates feed moves and amber indicates feed with M3/M4 and
positive S. These colors reflect programmed state only. Dimensions and Fit
path use the non-rapid paths when present. The outside-bed message checks
all XY paths, including travel, against this assumed work area.

The viewer projects onto XY and supports G0/G1, G2/G3 with incremental I/J
or signed R, G20/G21, G90/G91 and XY G92. G54 is assumed to have zero offset.
Z movement is omitted. Unsupported commands can reject a file with a line
number. Import limits are 32 MiB, 8192 bytes per line and 500000 XY moves.
The preview is a visualization, not a controller validation pass.

To run the parser regression checks:

    cmake -S ui -B build/ui -DPOWERSPEC_TESTS=ON
    cmake --build build/ui -j2
    ctest --test-dir build/ui --output-on-failure

## v0.5 Head profiles and focus

Run ./ui/install.sh to install the Qt SQLite driver and rebuild the app.
Open Focus → Edit for the default 7 W blue diode. Enter the head type, rated
optical power and available measurements. New starts blank. Copy duplicates
the current measurements for editing. Saving or importing selects the profile.
Give each head a unique name. Export writes the active profile as JSON.
Profiles and the active selection live in heads.sqlite under the Qt application
data directory for the current user. Mounted-head confirmation is a session
reminder cleared on profile changes and restart.

### Coordinate convention

Use millimeters and the same physical reference point on the head for both
measurements. Working distance is the measured gap from that point to a focused
surface. Focal length is a separate optical specification. With an empty bed,
record the gap and the corresponding machine Z at the same position. This
calculation assumes positive Z increases the gap by one millimeter per mm.

    desired gap = working distance + focus offset
    target Z = reference Z + object height + desired gap - empty bed gap + Z correction
    delta Z = target Z - current machine Z

A positive focus offset increases the requested gap. The signed Z correction
belongs to the individual head. Leave it at zero if the measured reference
already accounts for mounting geometry. X and Y offsets are stored for later
alignment. Object height and focus offset are temporary job inputs. Delta Z
appears only with a live machine position. Check travel and clearance before
manual adjustment. The calculation sends no movements or endstop changes.

Run the v0.4 test commands to check both profile storage and toolpath parsing.

## v0.6 NEJE integration checks

Update the v0.2 service while the machine is idle, keeping the existing serial
device selection, then rebuild the v0.5 interface on the Pi.

    sudo install -m 755 controller/powerspec.py /usr/local/bin/powerspec
    sudo systemctl restart powerspec.service
    ./ui/install.sh
    powerspec-ui

The NEJE adapter diagram specifies 12 V and a TTL/PWM input. The example PB3
assignment conflicts with PowerSpec X direction. The adapter has a local
full-power test button. Keep the head disconnected for these software checks.
The v0.1 firmware is motion only. Electrical thresholds, an accessible
modulation output, independent hardware cutoff, enclosure interlocks and
feedback still require hardware validation.

Open Preview, import a file, then open Checks. Scroll for the complete list.
Read controller settings while idle to query $$ without changing settings.
The values are a snapshot cleared on disconnect. The app compares the peak S
word with $30 only for a zero-based range. This percentage describes a command,
not measured power. File checks use the preview parser and assume M5 initially.
They report M3/M4 usage, final commanded state and assumed XY bed bounds.
No job is streamed. The adapter label describes the supplied diagram.

The service reads OPT and SIGNALS from $I+ and retains the latest A field
because grblHAL can omit unchanged accessories. Reports older than one second,
door or E-stop indications and unexpected active spindle reports block new
home, resume and jog requests. This does not stop motion already in progress.
Missing inputs remain unavailable. Software reports cannot confirm beam state.
Existing motion commissioning remains available on the original board.

Run python3 controller/test_checks.py for pseudo-terminal checks and the v0.4
CTest commands for file and head regression tests.

## v0.6.1 Left extruder fan bench target

The left hotend cooling fan is PF6 (FAN2 on the family schematic). The right
hotend fan is PC0. The dedicated bench target maps grblHAL's PWM-only spindle
to PF6, alternate function 3, TIM10 channel 1. TIM5 retains XYZ step timing.
PF6 starts low before motor current initialization. Both extruder sockets are
available for future motion. The standard make target retains motion-only mode.

Build with make -j4 fan2. The bench binary is build/fan2/powerspec-v0.6.1-fan2.bin.
It has a distinct board identity and a separate build directory. Update the Pi
service and UI as in v0.6. Under Checks look for the FAN2 bench identity and
variable output support. Firmware defaults apply to fresh settings. Read the
actual $32 setting after a firmware change.

Bench use only. Keep the NEJE adapter and laser disconnected. The fan socket
is a switched load connection. Its voltage, polarity, output topology and
power-up behavior require measurement on the particular board. Never connect
the fan terminal directly to the NEJE TTL input. The power stage requires an
appropriate interface and independent safety controls before laser operation.
The service accepts diagnostics and motion controls only. The firmware can
produce PWM through grblHAL, including from a separate serial sender.

## v0.7 Camera alignment

1. Set object height under Focus. Keep the bed at the same Z for calibration and capture.
2. Open Camera in the preview. Use Photo for a still image or Snap for a single frame. Enter /dev/video0, an HTTP(S) camera URL, an RTSP stream or rpi0. The installer includes ffmpeg. For rpi0 install rpicam-still or libcamera-still on the Pi.
3. Use a flat reference at the work surface height with marks at the four corners of the 200 × 148 mm work area. Tap the marks in machine coordinate order (0,0), (200,0), (200,148), (0,148). Use Corners to redo calibration.
4. Capture again with the workpiece in place. Drag the design to read the preview offset in millimeters. Reset XY clears it. Loading another job also resets placement. The offset does not edit G-code or move the machine.

The app recalls calibration for the same source, resolution and object height. Recalibrate after moving the camera or bed, changing zoom or cropping, or changing the surface plane. Height selects a saved calibration. The perspective correction assumes a flat surface and does not correct lens distortion. Check alignment against known marks before relying on measurements.

## v0.8 Live camera

Open Camera, enter a video source and tap Live. USB and network video use ffmpeg.
For rpi0 install rpicam-vid or libcamera-vid. Use Snap for a single-image URL.
The preview targets 5 fps. Freeze holds the latest frame for corner calibration
and design placement. Tap Live again to check placement. Leaving the panel
stops streaming. A stalled feed times out after 12 seconds. A retained frame
is a still image whenever the Live status disappears. Offsets remain preview-only.

## v0.9 Placement

Use Place in the preview to enter signed millimeter offsets. Apply updates the preview. Center and Reset act immediately. Center uses the design bounds excluding travel when available. The first rapid starts at the preview origin.

## v1.0 Export positioned copies

Import a job and select Place. Enter ΔX and ΔY and press Apply, or use Center.
Export placed copy writes a new file with the applied offsets. Existing files
are never replaced. Reimport the copy to inspect it with offsets reset to zero.
Export uses the imported snapshot through the first M2 or M30. Later lines are
omitted. The app neither transmits the copy nor commands motion.

Supported jobs use explicit G21 and G90 before or on the first XY move, which
must be G0 with both X and Y. Use a fixed coordinate system and no Z moves,
G92, relative mode or unit changes. Arc offsets stay relative. The exporter
reparses the output, checks all paths against the preview and checks bounds
against the nominal 200 × 148 mm bed. This does not verify physical registration,
the machine work origin or camera accuracy.

## PowerSpec USB firmware updates

Run from the laser repository on the Pi as a user with serial access and sudo.
Finish any job and disconnect laser and heater power before entering DFU.
This updater assumes the direct-flash STM32F407 layout at 0x08000000.

    sudo apt install dfu-util make gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi
    python3 tools/update-board.py

The updater pulls with --ff-only, stops the active powerspec service, checks the
USB board identity and state, builds the installed variant in a fresh directory,
and requests $DFU. It follows the physical USB port, skips the settings sector,
compares application readback, writes the vector sector with leave, then checks
the returning board identity before restarting a previously active service.
Use --no-pull for local changes or --build-only to validate without USB.
Use --variant fan2 or --variant standard to deliberately select a build.

For first conversion only, run the following with the actual Klipper port.
This replaces direct-flash Klipper. It requires USB Klipper with working
1200 baud bootloader entry, saves 1 MiB of flash in the home directory before
writing, initializes the settings sector and leaves Klipper stopped. Keep a
separate copy of the Pi configuration. Install the laser service using the
command printed on success. Keep Klipper from starting on subsequent boots
if the Pi is dedicated to this board.

    python3 tools/update-board.py --from-klipper /dev/ttyACM0

After a failed handoff or write, check the service and board state. If still in
DFU, inspect dfu-util -l and use the exact physical port reported for that board.
For example, for a standard laser board already in DFU use the following.

    python3 tools/update-board.py --no-pull --dfu 1-1.2 --variant standard

Recovery mode lacks serial identity checks and preserves sector 1. It does
not create a conversion backup. Start powerspec.service manually if it
was already stopped before recovery.

## v1.0.2 USB identity

USB now advertises PowerSpec / Ultra Laser GRBL. VID, PID, the per-MCU serial
and the grblHAL board reports are unchanged. Run the updater from the checkout
with python3 tools/update-board.py --no-pull after applying local patches.
The updater checks the new by-id link against the returning port, then migrates
the matching service device. Reinstall the Pi controller with
sudo ./controller/install.sh to deploy the updated service.
