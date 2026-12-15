# Alienware 16X Aurora Fan Control for Linux

A fan speed controller for the Alienware 16X Aurora (AC16251) on Linux,
achieved through reverse engineering of the ACPI/WMI interface.

<img width="918" height="795" alt="image" src="https://github.com/user-attachments/assets/4e1d98ca-fec4-41cd-a11b-a1cf585dfed1" />



## Hardware
- Machine: Alienware 16X Aurora AC16251
- CPU: Intel Core Ultra 9 275HX
- GPU: NVIDIA GeForce RTX 5070 Laptop
- Tested on: Arch Linux, kernel 6.18.24-1-lts

## How it works

Dell/Alienware exposes fan control through a proprietary WMI interface
(AWCCWmiMethodFunction) implemented in ACPI SSDT table AWCCTABL.

By decompiling the ACPI tables and reverse engineering the WMAX method,
we discovered the following protocol:

### Fan Control Commands (via /proc/acpi/call)

CPU fan speed (0-100%):
echo '\_SB.AMWW.WMAX 0 0x15 {0x02,0x32,SPEED,0x00}' > /proc/acpi/call

GPU fan speed (0-100%):
echo '\_SB.AMWW.WMAX 0 0x15 {0x02,0x33,SPEED,0x00}' > /proc/acpi/call

Thermal profiles:
echo '\_SB.AMWW.WMAX 0 0x15 {0x01,0xA0,0x00,0x00}' > /proc/acpi/call  # Balanced
echo '\_SB.AMWW.WMAX 0 0x15 {0x01,0xA1,0x00,0x00}' > /proc/acpi/call  # Performance
echo '\_SB.AMWW.WMAX 0 0x15 {0x01,0xA3,0x00,0x00}' > /proc/acpi/call  # Quiet
echo '\_SB.AMWW.WMAX 0 0x15 {0x01,0xAB,0x00,0x00}' > /proc/acpi/call  # Game Shift

Where SPEED is a hex value from 0x00 (0%) to 0x64 (100%).

### Fan IDs
- 0x32 = CPU fan
- 0x33 = GPU fan

## Installation

On Arch Linux, install Python 3, PyGObject (`python-gobject`), GTK 4, libadwaita
1.10 or later, and `sudo` (which provides `visudo`). Install the `acpi_call`
package that matches your kernel.

| Kernel | Module package |
| --- | --- |
| Standard Arch kernel | `acpi_call` |
| Arch LTS kernel | `acpi_call-lts` |
| Any kernel with matching headers | `acpi_call-dkms` |

Download the project:

```sh
git clone https://github.com/Hugo2049/alienware-16x-fan-control
cd alienware-16x-fan-control
```

From the repository directory, run the installer. It loads `acpi_call` and
configures it to load at boot.

```sh
sudo ./install.sh
```

To uninstall the app, helper, and system configuration, run this from the same
repository directory.

```sh
sudo ./uninstall.sh
```

## Security

The installer removes the old `/etc/sudoers.d/fancontroller` rule because it
gave a helper in a user-writable checkout root privileges. Any process running
as your user could modify that helper and run the modified code as root. The
replacement rule authorizes only the invoking user to run the fixed, root-owned
helper at `/usr/local/libexec/alienware-fan-control/fan-helper`.

## Usage

Launch **Alienware Fan Control** from the application menu or run
`alienware-fan-control` as your regular user. Select a preset or use the sliders
to set the CPU and GPU fan speeds.

### Settings

Open the header-bar menu to change these switches. All four are on by default.

- Show temperature graph
- Show fan RPM graph
- Read GPU temperature from NVIDIA when the GPU is awake
- Restore automatic control on exit

The NVIDIA temperature reading uses `nvidia-smi` when installed and the GPU is
awake. Otherwise the app uses the Dell Video sensor if available. The app remembers the mode you chose last (a preset or your manual slider speeds) and
applies it again when it opens, so the window always matches what the fans are doing.
Presets stay active after you close the app. With "Restore automatic control on exit"
enabled, manual slider speeds are undone when the app closes and the laptop's balanced
profile takes over again. Settings are saved in
`$XDG_CONFIG_HOME/alienware-fan-control/settings.json`, with
`~/.config/alienware-fan-control/settings.json` as the fallback.

### CLI usage

Speeds are decimal integers from 0 to 100. Profiles are `balanced`,
`performance`, `quiet`, and `gameshift`.

```sh
sudo /usr/local/libexec/alienware-fan-control/fan-helper cpu 75
sudo /usr/local/libexec/alienware-fan-control/fan-helper gpu 50
sudo /usr/local/libexec/alienware-fan-control/fan-helper both 80 60
sudo /usr/local/libexec/alienware-fan-control/fan-helper profile performance
```

Pass `--dry-run` before the command to print the ACPI calls without writing
them.

| Helper exit code | Meaning |
| --- | --- |
| `0` | Success |
| `2` | Invalid arguments |
| `3` | Unsupported laptop model |
| `4` | `acpi_call` kernel module is unavailable |
| `5` | ACPI call failed |

## Discovery Method

1. Dumped ACPI tables with acpidump
2. Decompiled SSDT tables with iasl
3. Found AWCCTABL SSDT containing AWCCWmiMethodFunction implementation
4. Reverse engineered WMAX method and AX24/AX26 sub-functions
5. Identified EC register writes via ECW1(0x21, speed) and ECW1(0x39, fan_id)
6. Confirmed via acpi_call kernel module

## Credits

Developed by Hugo (Hugo2049) with assistance from Claude (Anthropic).
The reverse engineering methodology, ACPI analysis, and protocol discovery
were worked out collaboratively through an iterative process of dumping
tables, reading ASL source, probing WMI interfaces on Windows, and
testing on Linux via acpi_call.

Claude: https://claude.ai
Anthropic: https://anthropic.com

### Contributors

- **[playmyskay](https://github.com/playmyskay)** — dynamic hwmon sensor discovery
  so temperatures work regardless of hwmon numbering (PR #1), live temperature
  and fan RPM history graphs (PR #2), and the original fix for the hard-coded
  helper path. Thank you, and sorry for closing PR #2 by mistake!
- **[My-Random-Thoughts](https://github.com/My-Random-Thoughts)** — reported the
  hard-coded helper path (issue #3).

## License
GPL-2.0
