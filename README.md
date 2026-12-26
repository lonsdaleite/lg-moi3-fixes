# LG MOI3 Fixes for Apple CarPlay

**English** · [Русский](README.ru.md)

Two fixes for SEAT and CUPRA cars with **LG MOI3** infotainment.

- **The map freezes, audio stops and the system reboots.** This can happen when a route ends or disappears. The fix prevents the navigation service from crashing when it looks for that route.
- **Your iPhone shows the wrong altitude in CarPlay.** If the car shows 85 m but your navigation app shows 850 m, this fix corrects the altitude the car sends to your phone.

## Supported firmware

Hold **MENU** to open the service menu and check the **Software** number.

Both fixes support **MU1989**. Version **1.1.0** adds support for **MU1940**, **MU1969**, and **MU1988**.

## Choose one download

| ZIP | Use it to… |
|---|---|
| **[Install](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.1.0/LG-MOI3-Fixes-Install.zip)** | Apply both fixes where supported. |
| [Check](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.1.0/LG-MOI3-Fixes-Check.zip) | See which fixes your unit supports without changing either program. |
| [Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.1.0/LG-MOI3-Fixes-Restore.zip) | Remove the fixes and restore the original programs. |

The installer checks each program separately. If it skips an unrecognized file, it can still apply the other fix.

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

Download **[Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.1.0/LG-MOI3-Fixes-Restore.zip)** and repeat the USB steps above with an empty drive. You do not need the original drive.

Look for `RESTORED` or `UNCHANGED factory` in `result.txt` for each fix you installed. For example, if installation skipped the altitude fix, `simplenav: RESTORED` and `carplay: SKIPPED` are expected. If Restore skips a previously installed fix, its removal is unconfirmed.

### Emergency recovery

Restore requires access to the update menu and only works on recognized files. It may skip a file damaged by an interrupted write. If you see `DANGER`, the unit fails to start, or recovery fails, we recommend asking a SEAT/CUPRA service centre to **reflash the original factory firmware for your specific head unit**.

---

<details>
<summary>Technical details</summary>

The [installer](src/installer.py) checks the full SHA-256 of each executable independently. Firmware and HMI version strings do not select a patch. The factory update menu must still accept the USB carrier.

The test vehicle used the `MQB37_SE_HIGH_EU` head unit with HMI `H42.325.153_OIWLargeSEAT_EU`.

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

### SHA-256 before and after patching

Restore returns each file to the factory hash in its own pair.

#### `/lge/app_rw/smartlink/simplenav/simplenav`

| Firmware | State | SHA-256 |
|---|---|---|
| MU1940 | Before | `925fe647edd907f6efda22a3920f46857e2cdfc114386ec9afc76b6074742db6` |
| MU1940 | After | `1965ee420c69ea0d251950b274de76183c38faf170af6f01af170ff229d065c7` |
| MU1969 | Before | `85d6aa341e11cca449d7d2582d228f8a25ce476627117d7b0ea388533b85150e` |
| MU1969 | After | `427210556313f30b61a27b63e39990fa94131cfe173879822278371a88231615` |
| MU1988 | Before | `f75f8f1926d88e5945e25556a3af661367e31bbb07d6c2611b8ccb773b5cb1cd` |
| MU1988 | After | `834fba2efd5e8e93e68414447518d1291ec4cc848fb404453f4b230ab5414425` |
| MU1989 | Before | `b30a3180126b618a23ee2069d681b5f1b957ca1d95824ef7ec63d39c7f89795a` |
| MU1989 | After | `8804a66fb365e6a8fbc8672cc3b99905f6d5edfb6260d3f98b2085746d385ff8` |

#### `/lge/app_rw/smartlink/carplay/carplay`

| Firmware | State | SHA-256 |
|---|---|---|
| MU1940 | Before | `796a7f7e4461010c2ff347838686af11c78132d24707d92515d321e1c9e5e37c` |
| MU1940 | After | `ab4dd4190f548005b2382ca47eab6a9d9bd345b0fcf31b86bed96c1adc70db8d` |
| MU1969 | Before | `a72282b3c7bd9330b9496871aacb51667ecb1d4a2cf086fc46fb838cefdb4b72` |
| MU1969 | After | `82f6b0b8ca45ae8a0ddc8ee7c9301775cec28e347075cea11c926e8638824839` |
| MU1988 | Before | `415911e408de71d388e7fac65d7cb409cff991de574c2bbf8d9be89aaa2e4181` |
| MU1988 | After | `46ebdf23d913c43fce91ae8599963b1c3eb709be391a4c47d857862b20252bf3` |
| MU1989 | Before | `ee8113e636e4465aabb482606ae2470d6746de6e73c1ca3e65d065a8e3cdfc0d` |
| MU1989 | After | `9ea68324bebb7fd4e98b95e9a94fb6aa07b1539c0cabcee0ca7ab48c41cff7ab` |

</details>
