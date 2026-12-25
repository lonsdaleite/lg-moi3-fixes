# LG MOI3 Fixes for Apple CarPlay

**English** · [Русский](README.ru.md)

Two fixes for SEAT and CUPRA cars with **LG MOI3** infotainment.

- **The map freezes, audio stops and the system reboots.** This can happen when a route ends or disappears. The fix prevents the navigation service from crashing when it looks for that route.
- **Your iPhone shows the wrong altitude in CarPlay.** If the car shows 85 m but your navigation app shows 850 m, this fix corrects the altitude the car sends to your phone.

## Choose one download

| ZIP | Use it to… |
|---|---|
| **[Install](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Install.zip)** | Apply both fixes where supported. |
| [Check](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Check.zip) | See which fixes your unit supports without changing either program. |
| [Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Restore.zip) | Remove the fixes and restore the original programs. |

**Compatibility:** Hold **MENU** to check your system information. Both fixes were tested separately on a 2023 CUPRA Leon with LG MOI3, software **1989** and HMI **H42.325.153**. The combined installer is a beta and has not yet been tested in a car. If you cannot confirm that your unit supports this USB update, stop here.

## Prepare the USB drive

Extract one ZIP on your computer. Copy the three folders and one file directly to an empty **FAT32** drive. When you open the drive, you should see:

```text
USB
├── Data/
├── Meta/
├── MOI3-FIXES/
└── fix_hw_partnumber.sh
```

Eject the drive safely. No files need editing.

## Run the update

> Keep the car parked with the ignition on and power stable. Losing power during a write can prevent the system from starting. Any of the three packages may reset the voice control language.

1. Plug the drive into the USB port used for wired CarPlay.
2. Hold **MENU**, select **Software update/versions** and confirm the restart into the red update menu.
3. Choose USB if prompted. Confirm the update and select **Resume** when prompted. Stop if the unit rejects the package.
4. Wait for the update and restart to finish before removing the drive.

## Check the result

On your computer, open **`MOI3-FIXES/result.txt`** on the drive. Check both lines separately. `simplenav` is the reboot fix and `carplay` is the altitude fix.

| Result | Meaning |
|---|---|
| `INSTALLED` or `UNCHANGED fixed` | The fix is in place. |
| `RESTORED` or `UNCHANGED factory` | The original program is in place. |
| `READ factory` / `READ fixed` | The fix is available / already installed. |
| `SKIPPED` | The file was missing or unrecognized. Nothing changed for that file. |

Keep a private copy of the `MOI3-FIXES` folder. It contains your results and any factory backups.

<details>
<summary>Warnings, errors or missing results</summary>

- **DANGER / NOT RUN unsafe state** — Stop. If the update menu is still open, do not press **Resume**. Keep the log and get help before continuing.
- **FAILED / NOT FINISHED / no new result** — Check the highest-numbered `log-N.txt` in the same folder. The car’s update screen alone cannot confirm success.
- **INSTALLED … WARNING counter** — The reboot fix is installed, but its counter may not record every occurrence.

</details>

## Undo the fixes

Download **[Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Restore.zip)** and repeat the USB steps above with an empty drive. Both lines in `result.txt` should say `RESTORED` or `UNCHANGED factory`. You do not need the original drive.

---

<details>
<summary>Technical details</summary>

The [installer](src/installer.py) checks the full SHA-256 of each executable independently. Firmware and HMI version strings do not select a patch. The factory update menu must still accept the USB carrier.

- [simplenav](src/simplenav.py) guards an empty route list and records prevented crashes in `/data/simplenav-fix.count`.
- [carplay](src/carplay.py) changes the altitude divisor from 100 to 1,000 in both the GNSS and dead reckoning paths that generate NMEA GGA sentences.

The head unit runs Python 2.7. Before writing, the installer checks update mode, service inactivity, partition layout, file ownership, permissions and SMACK labels. It briefly starts copies of simplenav for a startup check. It never starts a second CarPlay process.

Each write is verified by reading the file back and checking its SHA-256. If a write fails, the installer attempts to undo that operation. It stops further writes if it cannot verify recovery or confirm the shared partition is read-only again. Both services use `FailureAction=reboot-immediate`.

### Select just one fix

The first line of `MOI3-FIXES/action.txt` is the entire command. Use `read`, `install` or `restore`, optionally followed by `simplenav`, `carplay` or `all` (default). For example, `restore carplay` restores the original CarPlay executable and leaves the crash fix in place. The other line will say `NOT SELECTED`. Editing the action changes its checksum.

### Build and test from source

Use Python 3 on macOS or Linux. The builder extracts only the Data and Meta files listed in [carrier.sha256](carrier.sha256) from a local copy of the [HMI+ 1.21 Beta USB53 full ZIP](https://github.com/jilleb/lg-moi3-hmi-plus/releases/tag/v1.21beta). It verifies each file before building.

Run these commands from the repository root.

```sh
export MOI3_ZIP="/path/to/HMIPlus-1.21-Beta-MOI3-1988-1989-USB53-full.zip"
python3 -B build.py "$MOI3_ZIP" read
python3 -B build.py "$MOI3_ZIP" install
python3 -B build.py "$MOI3_ZIP" restore
python3 -B build.py "$MOI3_ZIP" restore --target carplay
```

Each build creates a directory under `build/` and a separate SHA-256 manifest. Use `--out` to choose a new output directory. Existing builds are never overwritten.

```sh
python3 -B -m unittest discover -s tests -v
```

Tests use synthetic images by default. Set `MOI3_STOCK` to a local `smartlink` directory containing `simplenav/simplenav` and `carplay/carplay` to test real files. Set `MOI3_ZIP` for the USB build test. Tests simulate system services, trial launches, SMACK and remounts.

</details>
