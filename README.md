# LG MOI3 Fixes

**English** · [Русский](README.ru.md)

One USB installer for two LG MOI3 infotainment fixes. It checks the SHA-256 hash of
each executable independently. A match for one file is enough to apply its fix, even
if the other file is missing or unknown. The installer does not use the firmware
number or HMI version to select fixes. The car does not need HMI+.

| Executable | Fix |
|---|---|
| [simplenav](src/simplenav.py) | Checks for an empty route list when subscribing to a navigation context. This prevents a crash that can reboot the head unit. The fix records each occurrence in `/data/simplenav-fix.count`. |
| [carplay](src/carplay.py) | Corrects altitude readings that are ten times too high. Both the GNSS and dead reckoning (DR) paths divide altitude by 1,000 when generating the NMEA GGA altitude field. |

Both fixes have been tested individually on a 2023 CUPRA Leon running firmware 1989.
**The combined installer has not yet been tested on a vehicle.** Neither fix changes
Bluetooth, Android Auto, HMI+ or emergency call handling.

## Choose an action

`MOI3-FIXES/action.txt` contains a single line. The first word selects the action.
The optional second word limits it to one executable. By default, both are selected.

| File contents | Result |
|---|---|
| `read` | Report both hashes and the number of recorded crash preventions, if available. Leave both executables untouched. |
| `install` | Apply each compatible fix. |
| `restore` | Revert each recognized fix. |
| `install simplenav` | Apply only the navigation crash fix. |
| `restore carplay` | Restore only the factory CarPlay executable, for example before a cluster map trial that requires its original SHA-256 hash. |

All three actions accept `simplenav`, `carplay` or `all`. The installer handles each selected file independently.

| Current SHA-256 | install | restore |
|---|---|---|
| Known factory hash | Apply the fix | Leave unchanged |
| Known patched hash | Leave unchanged | Restore the original bytes |
| Any other hash, including a partial write | Skip | Skip |
| File missing | Skip | Skip |

The combined installer recognizes both fixes even if you installed them separately.
Running `install` again leaves them in place. Running `restore` preserves the simplenav counter.

## Build the USB files

You need Python 3 and a local copy of the [HMI+ 1.21 Beta USB53 full ZIP](https://github.com/jilleb/lg-moi3-hmi-plus/releases/tag/v1.21beta).
The builder extracts only the Data and Meta files listed in [carrier.sha256](carrier.sha256)
and verifies their hashes. The factory update menu must also support this USB package.
The executable hash checks alone cannot establish that compatibility.

Run these commands from the repository root on macOS or Linux.

```sh
export MOI3_ZIP="/path/to/HMIPlus-1.21-Beta-MOI3-1988-1989-USB53-full.zip"
python3 -B build.py "$MOI3_ZIP" read
python3 -B build.py "$MOI3_ZIP" install
python3 -B build.py "$MOI3_ZIP" restore
python3 -B build.py "$MOI3_ZIP" restore --target carplay
```

Each command creates a directory under `build/` and a separate SHA-256 manifest.
The builder refuses to overwrite an existing directory. Use `--out` to choose a new
path. Editing `action.txt` by hand changes its hash.

## Prepare the USB drive and check the result

1. Check that the head unit supports the USB package. Start with `read`.
   Copy **the contents of one build directory** to the root of a FAT32 drive.
   The root should contain `Data`, `Meta`, `MOI3-FIXES` and `fix_hw_partnumber.sh`.
   Keep other installers and recovery markers off the drive. Verify the files
   against the manifest and leave space for backups.
2. Park the car, turn off the engine and keep the head unit powered throughout
   the update. Use **MENU → Software update/versions**. Do not remove the drive or
   interrupt power while the update is running. The factory update script may reset
   the voice control language settings. Do not run the installer from a normal SSH session.
3. Check the latest `MOI3-FIXES/result.txt` and `log-N.txt` on the drive. The factory
   update screen alone cannot confirm success. Each executable has its own result.
   `INSTALLED` and `RESTORED` include the final hash. `SKIPPED` means the file was
   missing or unknown, `UNCHANGED` means it was already in the requested state, and
   `NOT SELECTED` means it was outside the scope of the action. An exit code of zero
   can still include skipped files.
4. A `FAILED` result for one file does not undo a verified change to the other.
   **If you see `DANGER`, do not resume booting until the head unit has been checked.**
   If the result is missing, stale or says `NOT FINISHED`, inspect the log.
5. Keep the backups private. The installer saves each factory executable it replaces
   to the USB drive with its hash in the filename. A normal restore uses the original
   bytes stored in the patch definitions and works without the backups. The installer
   never forces a restore over an unknown file.

## Safety checks and tests

The [installer](src/installer.py) targets the head unit's Python 2.7 runtime and the
factory MOI3 partition layout. Before writing, it checks update mode, service inactivity,
the partition, file type, ownership, permissions and SMACK labels. It briefly starts
copies of simplenav to check that they run. It never starts a second CarPlay process.

After writing, the installer reads the file back and verifies its SHA-256 hash. If the
write fails, it tries to restore the file to its state before that operation. It stops
further writes if it cannot verify recovery or confirm that the shared partition is
read-only again. A power loss can interrupt a write and leave an unknown hash that
requires separate diagnosis. Both services use `FailureAction=reboot-immediate`.

```sh
python3 -B -m unittest discover -s tests -v
```

The tests use synthetic images by default. To test your own factory files, point
`MOI3_STOCK` to the `smartlink` directory containing `simplenav/simplenav` and
`carplay/carplay`. Set `MOI3_ZIP` to include the USB build test. The tests simulate
system services, trial launches, SMACK and remounts. No head unit or USB drive is required.
