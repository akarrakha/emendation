# Installing ZV-E10-Mods (`emendation`)

Install native feature unlocks (Exposure menu, AWB Lock, FTP, MFNR, 5 GHz Wi-Fi) on Sony ZV-E10 first generation, firmware 2.02 or 2.03.

---

## Before you start

- **Camera:** Sony ZV-E10 (1st gen), FW **2.02** (`30110_05.2025031501`, `terminal` backend) or **2.03** (`30110_06.2026060501`, `jiritsu` backend).
- **Backup:** Make a full raw eMMC backup (user area and B0/B1) with [`zv-e10-toolkit`](https://github.com/dino2048/zv-e10-toolkit) and verify hashes. One backup per camera is enough.
- **Toolkit:** Update your local `zv-e10-toolkit` to latest `main` (`git pull`). You need a `ready`, writable session with fast upload (`max_bytes >= 1 MiB`, `dest_scope` covering `/setting/zvm/`).

---

## Step 1: Start the toolkit session

Open one terminal and start the toolkit server:

```bash
cd /path/to/zv-e10-toolkit
sudo -E env LIBUSB_PATH=/usr/local/lib/libusb-1.0.dylib \
  .venv/bin/python -B -u host/zve10_terminal_server.py \
  --session-dir "/tmp/zve10-session" \
  --firmware 2.03 \
  --backend jiritsu \
  --owner-authorized-exec \
  --owner-authorized-write \
  --allow-module-swap
```

Adjust `--firmware` and `--backend` to match your camera:
- 2.02: `--firmware 2.02 --backend terminal`
- 2.03: `--firmware 2.03 --backend jiritsu`

### "Hangs on authenticating" = likely connected

If the server prints `Authenticating` and seems to hang, **that usually means it IS connected** — the camera is in service mode and the auth handshake is just slow. Keep the terminal open and wait for `ok` / `Connected`. Don't Ctrl+C unless it's been stuck for several minutes.

You should see something like:

```
Connected

ok
```

Leave this terminal running. Open a second terminal for the install commands.

---

## Step 2: Detect (preflight check)

From the `emendation` directory:

```bash
python3 tools/install.py detect \
  --toolkit-client /path/to/zv-e10-toolkit/host/zve10_terminal_client.py \
  --session-dir /tmp/zve10-session \
  --python /path/to/zv-e10-toolkit/.venv/bin/python
```

Review the output. You want:
- `legacy_menu: false` (or you understand the legacy 5 GHz state)
- `backup_differs: false` (or you have a reason)
- No "Unknown library build" errors

If `detect` fails, don't proceed to install. Check firmware version and session state first.

---

## Step 3: Install emendation core

```bash
python3 tools/install.py install \
  --toolkit-client /path/to/zv-e10-toolkit/host/zve10_terminal_client.py \
  --session-dir /tmp/zve10-session \
  --python /path/to/zv-e10-toolkit/.venv/bin/python
```

This writes to `/setting/zvm/` and appends one line to `/etc/ld.so.preload`. It does **not** touch `/setting/zvc/`, `/usr`, or Backup.

If you want custom feature flags, copy `zvm.cfg.example` to `zvm.cfg`, edit it, and add `--config zvm.cfg`.

---

## Step 4: Install extensions (optional)

If you added `emn-extended` as a submodule under `extensions/extended`, install it separately:

```bash
python3 tools/extension.py install \
  --toolkit-client /path/to/zv-e10-toolkit/host/zve10_terminal_client.py \
  --session-dir /tmp/zve10-session \
  --extension emn-extended \
  --force
```

The `--force` is required because the extension writes to `/setting/zvc/` and uses a kernel module — that's outside `emendation`'s core safety boundaries (`AGENTS.md`), so the orchestrator blocks it unless you explicitly opt in.

This installs Custom LUT, double exposure, focus bracketing, screen calibration, touch control, and zoom lever remapping to `/setting/zvc/`. Tab 7 ("自定义") appears in the camera menu after cold boot.

---

## Step 5: Cold boot (required)

Both `emendation` and extensions require a cold boot — warm boot can skip the preload line:

1. Close the toolkit server (Ctrl+C in its terminal).
2. Unplug USB.
3. Remove the battery.
4. Reinsert the battery and power on.

**Do not skip this.** After cold boot:
- `emendation`: check `/tmp/zvm_mod.log` on the camera.
- `emn-extended`: press `MENU` → look for Tab 7「自定义」. If it doesn't appear, see the extension's `docs/wbi.md` for WBI handling.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Server hangs on `Authenticating` | Usually means it's connected | Wait for `ok` / `Connected`; don't interrupt |
| `busybox failed: mkdir: can't create directory '/setting/zvc/.maintenance-lock': File exists` | Stale lock from aborted install | Remove it: `busybox rmdir /setting/zvc/.maintenance-lock` via toolkit client shell |
| `Unexpected camera version` | Wrong `--firmware`/`--backend` | Match flags to your camera's FW (2.02/terminal or 2.03/jiritsu) |
| `falling back to slow shell upload` | Old toolkit | `git pull` in `zv-e10-toolkit` first |
| Tab 7 missing after cold boot | WBI warm boot | See extension `docs/wbi.md` |
| Install refuses with safety warnings | Extension outside core boundaries | Use `--force` to proceed |

---

## Safety boundaries

`emendation` core only writes to `/setting/zvm/`, one exclusive line in `/etc/ld.so.preload`, and `/tmp/zvm_mod.log`. It **never** touches `/setting/zvc/`, `/usr`, or Backup, and never loads a kernel module.

Extensions (like `emn-extended`) are separate projects with their own `AGENTS.md`. They may write to `/setting/zvc/` and use kernel modules. The core orchestrator never performs those writes itself — it delegates to each extension's own installer through a shared toolkit session.
