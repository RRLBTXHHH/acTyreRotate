# acTyreRotate V1.2 for Assetto Corsa

[Download the install ZIP](https://github.com/RRLBTXHHH/acTyreRotate/releases/download/v1.2/acTyreRotate_v1.2.zip) · [Source and license](https://github.com/RRLBTXHHH/acTyreRotate/tree/v1.2) · [中文指南](https://github.com/RRLBTXHHH/acTyreRotate/blob/v1.2/docs/USAGE.md)

Original developer **LIUZR** (GitHub username `carl0900`). Maintained by RRLBTXHHH. Distributed under GPL-3.0-only without warranty.

## Install or upgrade

1. Use Assetto Corsa on Windows with a Custom Shaders Patch (CSP) build that supports Lua apps and DirectWrite. No Python runtime or Pure filter is required. The minimum CSP build has not been established.
2. Exit the driving session. Back up your old app outside the game directory and note its position and scale. Disable the old Python app in Content Manager under Settings → Assetto Corsa → Apps. Both early builds used version 1.0. Check `apps/python` versus `apps/lua` to identify them.
3. Drag `acTyreRotate_v1.2.zip` into Content Manager and confirm installation in the download list. Alternatively, merge the ZIP's `apps` folder into the game folder beside `acs.exe`. If you downloaded a GitHub source archive, open its wrapper directory first.
4. Check that `apps/lua/acTyreRotate/` directly contains `manifest.ini`, `icon.png` and `acTyreRotate.lua`. Enable the Lua app if your CSP build provides a switch.
5. Start a practice session, move the pointer to the right edge of the screen, open **acTyreRotate** and position it on your HUD. Open app settings and verify `acTyreRotate v1.2 Settings`. The old Python INI and window placement are not imported.

## Read the display

The top row is the front axle. Left and right correspond to the driver's view. White numbers above and below the tyres are pressures in PSI. The numbers inside the tyres are core temperatures in °C. Blue indicates cold, green the estimated operating range, and orange or red high temperatures.

The elastic outer strip shows smoothed normalized slip. White highlights near `ndSlip = 1.0` are optional. An empty red outline signals a nearly unloaded wheel at speed. The separate thin vertical bars shrink as predicted tyre life runs out.

The center shows the lowest valid remaining-lap estimate. With a usable wear curve, the target is the 94% grip point. Live consumption gradually takes over between approximately 0.35 and 1.2 laps when data permits. Without a usable curve, the app waits for measurable wear and at least 0.35 laps of valid progress. Changing tyres or sessions can restart sampling. Treat this estimate as guidance. It does not account for fuel or pit rules.

| Display | Meaning |
| --- | --- |
| `-- Laps` | Insufficient data. Leave the pits and drive a clean lap. |
| `NO WEAR` | Tyre consumption is off or effectively zero. |
| `99+ Laps` | At least 99.5 estimated laps left. |
| White / yellow / red | At least 3 laps / 1 to under 3 laps / less than 1 lap. |

## Adjust the HUD

Use the central minus and plus buttons for 0.1 steps. Three plus clicks from 1.0x give 130%. CSP stores the app settings via `ac.storage`. Check window placement on each HUD desktop.

| Setting | Default | Range and effect |
| --- | --- | --- |
| HUD Scale | 1.00 | 0.50–2.50 |
| Background Opacity | 0.00 | 0–1, transparent to opaque |
| Elastic Damping | 0.52 | 0.30–1.00, higher values reduce bounce |
| Green Max | 0.60 | 0.30–0.90, green threshold |
| Yellow Max | 1.10 | 1.02–1.80, yellow threshold |
| Full Red | 2.50 | 1.50–4.00, effective minimum is Yellow Max + 0.40 |
| Peak Grip White Glow Hint | On | Toggle the white highlight |

**Reset Defaults** resets all seven values, including scale.

## Troubleshooting and removal

For duplicate windows, disable the Python version and start a new session. If the app is missing, check for nested folders, a filtered app list or another HUD desktop. For missing estimates, try a stock car with wear enabled. [Report issues](https://github.com/RRLBTXHHH/acTyreRotate/issues) with CSP version, car, compound, track, session type, consumption rate, steps and a redacted Lua log excerpt.

To uninstall, exit the session and move only `apps/lua/acTyreRotate/` outside the game directory. Restore your backup to roll back. The [Python v1.0 snapshot](https://github.com/RRLBTXHHH/acTyreRotate/tree/v1.0) includes both `apps` and `content` folders. Merge both and re-enable the Python app if reverting to it.
