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
