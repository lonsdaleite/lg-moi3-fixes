# LG MOI3 Fixes for Apple CarPlay

**English** · [Русский](README.ru.md)

If CarPlay navigation makes your infotainment system freeze and restart, or your iPhone shows an altitude ten times too high, these fixes may help. For SEAT and CUPRA cars with LG MOI3. All you need is a computer and a USB drive.

## Do I need these fixes?

**The map freezes, the sound cuts out and the whole screen restarts.** This can happen shortly after you start the car with CarPlay navigation active. When a route ends or disappears, the car can try to display a route that no longer exists. That can crash the navigation service and reboot the entire infotainment system. The first fix handles the empty route safely.

**Your iPhone shows an altitude ten times too high in CarPlay.** For example, the car shows 85 m and your phone shows 87 m on its own, but the same app jumps to 850 m when connected to CarPlay. The second fix corrects the units the car sends to the iPhone.

If the screen stays on but Bluetooth or Full Link disappears after a restart, that is a separate problem. These fixes do not address it.

## Check your car before downloading

Park the car and **press and hold MENU** on the infotainment system. Check the software information in the service menu. You can do this without inserting a USB drive.

The reference car is a **2023 CUPRA Leon** with an **LG MOI3** unit, software **1989** and HMI **H42.325.153**. Each fix has been tested separately on that car. **The combined USB installer is a beta and has not yet been tested in a car.**

The car model alone does not establish compatibility. If you cannot confirm that you have the same type of unit and a compatible update menu, stop here. The installer skips unfamiliar files, but it cannot check the update menu before the car starts the USB package.

## Download one ZIP

| What you want to do | Download |
|---|---|
| Fix both problems in one visit to the car | **[Install fixes](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Install.zip)** |
| Remove these fixes and put the original files back | **[Restore originals](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Restore.zip)** |
| See which fixes apply without changing either program | [Check compatibility](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Check.zip) |

Use the links above. GitHub’s **Code → Download ZIP** and **Source code** downloads contain developer files. The three packages above are ready for the car. Each one already has the correct action selected.

> **Before you start:** All three packages use the car’s update process, which can reset the voice control language settings, even during a compatibility check. A power interruption during installation or restore can leave the infotainment system unable to start.

## 1. Prepare the USB drive

1. Use an empty USB drive formatted as **FAT32**. Formatting erases the drive, so save anything you need first.
2. Extract the ZIP on your computer. Open the extracted folder until you see the four items below.
3. Copy **all four items directly onto the drive**. When you open the USB drive, you should see them immediately.

```text
USB
├── Data/
├── Meta/
├── MOI3-FIXES/
└── fix_hw_partnumber.sh
```

Do not copy the ZIP itself or the folder containing those four items. Do not mix packages on one drive. No files need editing. Eject the drive safely.

## 2. Run it in the car

1. Keep the car parked, the ignition on and the power supply to the infotainment system stable until the update and restart are complete.
2. Plug the drive into the car’s USB **data** port. Use the port you would use for wired CarPlay.
3. Press and hold **MENU**. Select **Software update/versions** and confirm the restart into the red update menu.
4. Select the USB update if prompted. Confirm the update and follow the **Resume** prompts. If the car rejects the package, stop.
5. Leave the USB drive connected and keep the power on until the update and restart have finished. Then take the drive back to your computer.

## 3. Check what happened

Open **`MOI3-FIXES/result.txt`** on the USB drive. The car’s update screen alone cannot tell you whether both fixes worked.

A successful installation looks like this, with the long file identifiers shortened here.

```text
action=install
simplenav: INSTALLED 8804a66f...
carplay: INSTALLED 9ea68324...
```

**`simplenav` is the freeze and reboot fix. `carplay` is the altitude fix.** Read both lines. One can succeed while the other is skipped.

| What the line says | What it means |
|---|---|
| `INSTALLED` or `UNCHANGED fixed` | The fix is in place. |
| `RESTORED` or `UNCHANGED factory` | The original program is in place. |
| `READ factory` / `READ fixed` | The check recognizes the original / already fixed program. |
| `SKIPPED` | The program is missing or unrecognized. It was left untouched. |
| `INSTALLED … WARNING counter` | The freeze fix is installed, but the counter may not record how often it helps. |
| `FAILED`, `NOT FINISHED` or no new result | Keep the drive and check the highest-numbered `log-N.txt` in the same folder. Do not assume the update worked. |
| `DANGER` or `NOT RUN unsafe state` | Stop. If still in the update menu, do not press **Resume**. Keep the log and get help before attempting another update. |

Keep a private copy of the entire `MOI3-FIXES` folder, including the original files ending in `.factory`. Do not upload those backups.

## How to undo the fixes

1. Save your results and backups first. Use an empty FAT32 drive or clear the previous package from the drive after saving it.
2. Download **[Restore originals](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v0.1.0-beta.1/LG-MOI3-Restore.zip)**. Repeat steps 1–3 above with that ZIP.
3. In `result.txt`, look for `action=restore` and **`RESTORED`** or **`UNCHANGED factory`** on each line.

Restore works even if you lost the original USB drive. It recognizes the same fixes installed separately. It leaves other software and the navigation counter in place. It cannot repair an unknown or partly written file.

---

## Technical details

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
