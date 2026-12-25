# LG MOI3 Fixes for Apple CarPlay

**English** · [Русский](README.ru.md)

Two fixes for SEAT and CUPRA cars with **LG MOI3** infotainment.

- **The map freezes, audio stops and the system reboots.** This can happen when a route ends or disappears. The fix prevents the navigation service from crashing when it looks for that route.
- **Your iPhone shows the wrong altitude in CarPlay.** If the car shows 85 m but your navigation app shows 850 m, this fix corrects the altitude the car sends to your phone.

## Choose one download

| ZIP | Use it to… |
|---|---|
| **[Install](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.0.0/LG-MOI3-Fixes-Install.zip)** | Apply both fixes where supported. |
| [Check](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.0.0/LG-MOI3-Fixes-Check.zip) | See which fixes your unit supports without changing either program. |
| [Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.0.0/LG-MOI3-Fixes-Restore.zip) | Remove the fixes and restore the original programs. |

## Check compatibility

Hold **MENU** to open the service menu. Compare your system information with the 2023 CUPRA Leon used to test both fixes.

| Setting | Tested configuration |
|---|---|
| Head unit | LG MOI3 · `MQB37_SE_HIGH_EU` |
| Software | **1989** |
| HMI | `H42.325.153_OIWLargeSEAT_EU` |

If the details differ or you cannot identify the unit, confirm it supports this USB package before continuing. **Check** also uses the update menu. It checks each program separately and skips files it does not recognize.

## Prepare the USB drive

Extract one ZIP on your computer. Copy the three folders and one file directly to an empty **FAT32** drive. When you open the drive, you should see:

```text
USB
├── Data/
├── Meta/
├── MOI3-FIXES/
└── fix_hw_partnumber.sh
```

By default, Install applies each fix it supports. To check altitude, compare readings in the same iPhone app at the same spot before and after connecting to CarPlay. If the altitude is already correct, select only the reboot fix.

<details>
<summary>How to install or remove just one fix</summary>

After copying Install or Restore to the drive, open `MOI3-FIXES/action.txt` in a text editor. Replace its contents with one command from the table and save the file.

| Fix | Install | Remove |
|---|---|---|
| Reboots | `install simplenav` | `restore simplenav` |
| Altitude | `install carplay` | `restore carplay` |

The other program stays unchanged and its result reads `NOT SELECTED`.

</details>

Eject the drive safely.

## Run the update

> Keep the car parked with the ignition on and power stable. Losing power during a write can prevent the system from starting. Any of the three packages may reset the voice control language.

1. Plug the drive into the USB port used for wired CarPlay.
2. Hold **MENU**, select **Software update/versions** and confirm the restart into the red update menu.
3. Choose USB if prompted. Confirm the update and select **Resume** when prompted. Stop if the unit rejects the package.
4. Wait for the update and restart to finish before removing the drive.

## Check the result

The update screen does not show the outcome of each fix. After the restart, use your computer to open **`MOI3-FIXES/result.txt`** on the drive. Check both lines separately. `simplenav` is the reboot fix and `carplay` is the altitude fix.

| Result | Meaning |
|---|---|
| `INSTALLED` or `UNCHANGED fixed` | The fix is in place. |
| `RESTORED` or `UNCHANGED factory` | The original program is in place. |
| `READ factory` / `READ fixed` | The fix is available / already installed. |
| `SKIPPED` | The file was missing or unrecognized. Nothing changed for that file. |

Keep a private copy of the `MOI3-FIXES` folder. It contains your results and any factory backups.

**If you see `DANGER` or `NOT RUN unsafe state`**, the installer could not verify that the system is safe. Even if the unit has already restarted, do not run the packages again. Keep the drive and follow the [emergency recovery advice](#emergency-recovery).

<details>
<summary>Other warnings and errors</summary>

- **FAILED / NOT FINISHED / no new result** — Check the highest-numbered `log-N.txt` in the same folder.
- **INSTALLED … WARNING counter** — The reboot fix is installed, but its counter may not record every occurrence.

</details>

## Undo the fixes

Download **[Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.0.0/LG-MOI3-Fixes-Restore.zip)** and repeat the USB steps above with an empty drive. You do not need the original drive.

Look for `RESTORED` or `UNCHANGED factory` in `result.txt` for each fix you installed. For example, if installation skipped the altitude fix, `simplenav: RESTORED` and `carplay: SKIPPED` are expected. If Restore skips a previously installed fix, its removal is unconfirmed.

### Emergency recovery

Restore requires access to the update menu and only works on recognized files. It may skip a file damaged by an interrupted write. If you see `DANGER`, the unit fails to start, or recovery fails, we recommend asking a SEAT/CUPRA service centre to **reflash the original factory firmware for your specific head unit**.

---

<details>
<summary>Technical details</summary>

The [installer](src/installer.py) checks the full SHA-256 of each executable independently. Firmware and HMI version strings do not select a patch. The factory update menu must still accept the USB carrier.

- [simplenav](src/simplenav.py) guards an empty route list and records prevented crashes in `/data/simplenav-fix.count`.
- [carplay](src/carplay.py) changes the altitude divisor from 100 to 1,000 in both the GNSS and dead reckoning paths that generate NMEA GGA sentences.

The head unit runs Python 2.7. Before writing, the installer checks update mode, service inactivity, partition layout, file ownership, permissions and SMACK labels. It briefly starts copies of simplenav for a startup check. It never starts a second CarPlay process.

Each write is verified by reading the file back and checking its SHA-256. If a write fails, the installer attempts to undo that operation. It stops further writes if it cannot verify recovery or confirm the shared partition is read-only again. Both services use `FailureAction=reboot-immediate`.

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
