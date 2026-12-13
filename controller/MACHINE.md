# PowerSpec Ultra machine configuration

Run `sudo ./controller/install.sh` from the repository on the Pi as the
normal machine user. It seeds ~/powerspec_data/config/machine.cfg once.
Reinstalling preserves edits. The systemd service reads a snapshot at
startup through LoadCredential, with ProtectHome still enabled.

Run `powerspec check-config` as that user to validate without a board.
An optional path checks another file. The output includes the target
grblHAL settings in mm, steps/mm, mm/min and mm/s². After edits, with the
machine idle and the laser disconnected, run

    powerspec check-config && sudo systemctl restart powerspec.service
    powerspec status

Wait for connected=true. Restart powerspec-screen@digital.service after
changing touch pressure (replace digital with the screen account).
Calibration stays in the existing touch.json. Local and SSH clients use
the controller's travel for preview, placement, export and camera mapping.
A new XY size requires camera alignment for that size.

The template follows powerspec-ultra-klipper/profiles/printer.cfg.
XY velocity increases from the firmware default 10 to 80 mm/s, Z from
2 to 5 mm/s. Acceleration increases from 50 to 500 and 10 to 50 mm/s².
Manual jog caps stay at 600 and 120 mm/min respectively. Verify physical
travel and head clearance before operating. Travel alone does not enable
soft limits. The profile does not change laser output, homing enable,
pin polarity, current, or Klipper files. Board coordinates retain their
grblHAL convention. The preview uses positive work coordinates.

After identification on connection the controller compares $+ with the
profile. It changes only differing settings, checks Idle before each
write and reads back the result. With homing enabled it adds bit 9 to
$22 for per-axis rates. Otherwise those rates remain pending until a
reconnect with homing enabled. No homing command is sent. The shared $27
is 3 mm, including Z. Junction deviation remains as set on the board.

Writes persist individually. A failed sync may leave partial changes.
Check the service log and correct the cause before restarting. The
controller blocks motion on sync failure. Reverting the Git patch alone
does not restore previous board settings. Record existing values with
`powerspec settings` before first installation.
