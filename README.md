# LG MOI3 Fixes for Apple CarPlay

**English** · [Русский](README.ru.md)

Four fixes for SEAT and CUPRA cars with **LG MOI3** infotainment.

- **The map freezes, audio stops and the system reboots.** This can happen when a route ends or disappears. The fix prevents the navigation service from crashing when it looks for that route.
- **Your iPhone shows the wrong altitude in CarPlay.** If the car shows 85 m but your navigation app shows 850 m, this fix corrects the altitude the car sends to your phone.
- **CarPlay and Bluetooth stop working after the infotainment restarts.** CarPlay may appear for a few seconds and then disappear until you switch the car off and wait. This fix keeps both working after a restart.
- **The menu stutters during the first minutes, for example when you leave CarPlay.** The menu waits for a processor behind services that are still starting. This fix lets it go first.

## Supported firmware

Hold **MENU** to open the service menu and check the **Software** number.

The reboot and altitude fixes support **MU1940**, **MU1969**, **MU1988** and **MU1989**. The reconnection fix supports **MU1988** and **MU1989** only. The menu fix has been tried on **MU1989** and needs the same interface launcher.

## Choose one download

| ZIP | Use it to… |
|---|---|
| **[Install](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.4.0/LG-MOI3-Fixes-Install.zip)** | Apply all four fixes where supported. |
| [Check](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.4.0/LG-MOI3-Fixes-Check.zip) | See which fixes your unit supports without changing anything. |
| [Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.4.0/LG-MOI3-Fixes-Restore.zip) | Remove the fixes and restore the original files. |

The installer checks each fix separately. If it skips one because of an unrecognized file, it can still apply the others.

## Prepare the USB drive

Extract one ZIP on your computer. Copy the three folders and one file directly to an empty **FAT32** drive. When you open the drive, you should see:

```text
USB
├── Data/
├── Meta/
├── MOI3-FIXES/
└── fix_hw_partnumber.sh
```

By default, Install applies each fix it supports. To check altitude, compare readings in the same iPhone app at the same spot before and after connecting to CarPlay. If the altitude is already correct, leave out the altitude fix and install the others one at a time.

<details>
<summary>How to install or remove just one fix</summary>

After copying Install or Restore to the drive, open `MOI3-FIXES/action.txt` in a text editor. Replace its contents with one command from the table and save the file.

| Fix | Install | Remove |
|---|---|---|
| Reboots | `install simplenav` | `restore simplenav` |
| Altitude | `install carplay` | `restore carplay` |
| Reconnection | `install reconnect` | `restore reconnect` |
| Menu | `install menu` | `restore menu` |

The other fixes stay unchanged and their results read `NOT SELECTED`.

</details>

Eject the drive safely.

## Run the update

> Keep the car parked with the ignition on and power stable. Losing power during a write can prevent the system from starting. Any of the three packages may reset the voice control language.

1. Plug the drive into the USB port used for wired CarPlay.
2. Hold **MENU**, select **Software update/versions** and confirm the restart into the red update menu.
3. Choose USB if prompted. Confirm the update and select **Resume** when prompted. Stop if the unit rejects the package.
4. Wait for the update and restart to finish before removing the drive.

## Check the result

The update screen does not show the outcome of each fix. After the restart, use your computer to open **`MOI3-FIXES/result.txt`** on the drive. Check every line separately. `simplenav` is the reboot fix, `carplay` is the altitude fix, `reconnect` is the reconnection fix and `menu` is the menu fix.

| Result | Meaning |
|---|---|
| `INSTALLED` or `UNCHANGED fixed` | The fix is in place. |
| `RESTORED` or `UNCHANGED factory` | The original file is in place. |
| `READ factory` / `READ fixed` | The fix is available / already installed. |
| `READ partial` | The reconnection or menu fix is incomplete or from another version. Run Install or Restore. |
| `SKIPPED` | A file was missing or unrecognized. Nothing changed for that fix. |

Keep a private copy of the `MOI3-FIXES` folder. It contains your results and any factory backups.

**If you see `DANGER` or `NOT RUN unsafe state`**, the installer could not verify that the system is safe. Even if the unit has already restarted, do not run the packages again. Keep the drive and follow the [emergency recovery advice](#emergency-recovery).

<details>
<summary>Other warnings and errors</summary>

- **FAILED / NOT FINISHED / no new result** — Check the highest-numbered `log-N.txt` in the same folder.
- **INSTALLED … WARNING counter** — The reboot fix is installed, but its counter may not record every occurrence.

</details>

## Undo the fixes

Download **[Restore](https://github.com/lonsdaleite/lg-moi3-fixes/releases/download/v1.4.0/LG-MOI3-Fixes-Restore.zip)** and repeat the USB steps above with an empty drive. You do not need the original drive.

Look for `RESTORED` or `UNCHANGED factory` in `result.txt` for each fix you installed. For example, if installation skipped the altitude fix, `simplenav: RESTORED` and `carplay: SKIPPED` are expected. If Restore skips a previously installed fix, its removal is unconfirmed.

### Emergency recovery

Restore requires access to the update menu and only works on recognized files. It may skip a file damaged by an interrupted write. If you see `DANGER`, the unit fails to start, or recovery fails, we recommend asking a SEAT/CUPRA service centre to **reflash the original factory firmware for your specific head unit**.

---

<details>
<summary>Technical details</summary>

The [installer](src/installer.py) checks the full SHA-256 of each executable independently. Firmware and HMI version strings do not select a patch. The factory update menu must still accept the USB carrier.

The test vehicle used the `MQB37_SE_HIGH_EU` head unit with HMI `H42.325.153_OIWLargeSEAT_EU`.

### What was broken and how it is fixed

**Reboots, [simplenav](src/simplenav.py).** When a route ends, the navigation service clears its route list, but the interface can still ask for that route. The service then reads the first entry of an empty list and crashes, and the system reboots. The patch checks for an empty list first. It records prevented crashes in `/data/simplenav-fix.count`.

**Altitude, [carplay](src/carplay.py).** The altitude is stored in millimetres but converted as if it were in centimetres. The patch changes the divisor from 100 to 1,000 in both the GNSS and dead reckoning paths that generate NMEA GGA sentences.

**Reconnection, [reconnect](src/reconnect.py).**

1. At startup, a pulse of a few milliseconds appears on the emergency mute input before the sound processor is ready.
2. The audio service queues a mute command and runs it after the input is already off. The channel `FCT_AMP_ECALL_MUTE` stays on, although the service itself wants it off.
3. The interface takes this for an emergency call. CarPlay is closed and Bluetooth is turned off.

A small [guard script](src/mute_guard.py) watches the channel for up to a minute after each start. If the mute is stuck and neither the input nor the emergency unit requests it, the guard asks the audio service to release it, normally once and at most three times. In the test car this took about 0.4 seconds, long before the interface reported a call. A real mute request is left alone. If one arrives at the same moment, the guard puts it back.

The fix works around the queue error and does not change the factory audio service. The [installer](src/launcher.py) puts the guard in `/vw/lg-moi3-fixes/` and adds one marked block to the interface launcher `/vw/hmiroot.sh`. The block runs in the background, so the interface starts even if the guard fails. If the unit restarts right after a request on two starts in a row, the guard switches itself off. Check then reports `switched itself off`, and Install enables it again.

The guard does not run in the update menu and does not need HMI+. You can install or remove HMI+ before or after it. The guard only works with the exact audio service files from MU1988 and MU1989, which contain the same code. A factory firmware update may remove it. The log is in `/run/mute-guard.log` until the next restart.

**Menu, [menu](src/menu.py).** All drawing and touches go through one thread, `UI-Thread`. Voice control, navigation and other services start for more than a minute and use the same processors. On the test car the menu waited for a processor for 0.35 to 0.7 seconds each time CarPlay was closed 45 to 65 seconds after a start, although it already had a high ordinary priority.

A [small script](src/menu_priority.py) gives this thread real time priority 1 once after each start of the interface. With it the wait fell to 1 or 2 milliseconds. The screen compositor has priority 2 and stays ahead. Threads that the menu starts do not inherit the priority. The work of the menu itself, about a second per opened screen, does not get shorter.

The script is installed next to the guard with its own block in the launcher. Either fix works without the other and without HMI+. Packages before 1.4.0 do not know the menu block and refuse to change the launcher while it is there. The log is in `/run/menu-priority.log` until the next restart.

### How the installer works

The head unit runs Python 2.7. Before patching a program, the installer checks update mode, service inactivity, partition layout, file ownership, permissions and SMACK labels. It briefly starts copies of simplenav for a startup check. It never starts a second CarPlay process.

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

Restore returns each file to the factory hash in its own pair. The reconnection and menu fixes remove their blocks and files instead, leaving the rest of the launcher as it is.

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
