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
