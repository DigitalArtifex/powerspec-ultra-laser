# PowerSpec Laser UI v1.3

## UI navigation and window mode

The Pi session launches the application with `--local --kiosk`. Kiosk mode
uses a frameless window and a persistent left navigation rail with Control,
Job, Focus and Checks pages. Hold, Resume, Cancel and Reset remain available
across pages. Desktop launches retain normal window decorations.

## Pi display

The ILI9488 is on the STM32, not a Raspberry Pi HDMI output. The screen
requires firmware built with Src/panel.c and the matching controller service.
Use the existing firmware workflow on the Pi. Applying this patch and building
the UI do not flash the board. After updating the board, from the checkout
as the Pi user run

    sudo ./controller/install.sh
    ./ui/install.sh --screen

The first command should report a verified connection. Supply the board's
/dev/serial/by-id path to that command if several devices are connected.
The second enables and starts powerspec-screen@USER.service at boot. Use one
screen service for this display. Stop a previous KlipperScreen session on a
dedicated conversion Pi before enabling the new service.

On first boot hold each cross until sampled, then lift. The fourth point
checks calibration. To calibrate again run

    rm -f ~/.config/powerspec-laser/touch.json
    sudo systemctl restart "powerspec-screen@$USER.service"

For diagnostics or to disable automatic startup

    journalctl -u "powerspec-screen@$USER.service" -b -n 50
    sudo systemctl disable --now "powerspec-screen@$USER.service"

Cage runs headless at 480 x 320. The private wayvnc Unix socket carries pixels
and pointer events. The bridge sends changed 8 x 8 tiles with 16 colours and
reads XPT2046 samples through the controller's existing USB connection. Large
changes and camera video can take time to repaint. Display and touch polling
pause while a serial command such as homing is outstanding. Do not depend on
the screen for emergency stopping. The Pi screen is locked to the local
controller and runs without Klipper or Moonraker.

## Workstation

Use ./ui/install.sh on Debian or build with CMake and install an OpenSSH
client. The Pi must run sshd with Unix socket forwarding enabled. The remote
user needs dialout access to /run/powerspec/control.sock. On the workstation
verify the Pi host key and configure SSH key or agent login. For example

    ssh digital@klipper-lcnc
    ssh -o BatchMode=yes digital@klipper-lcnc powerspec status
    powerspec-ui --ssh digital@klipper-lcnc --port 22

The first command opens an interactive session. Exit before running the next
two locally. Use a hostname, IPv4 address or SSH config alias. The top right
status button selects Local or SSH and saves the choice on this workstation.
Select Local to clear it. The --local flag forces a local-only session without
changing the saved preference. SSH retries after disconnection. A new request
uses a separate socket so an outstanding home does not block hold or reset.
No controller TCP listener or public VNC server is required.

This shares machine status and controls. Jobs, profiles, camera sources and
preview placement belong to each UI instance. The remote Pi service still
needs to verify the board before controls become available.

Adapted from DigitalArtifex/powerspec-ultra-klipper, including the Cage
session, WayVNC RFB client, panel timings, palette and touch calibration.
