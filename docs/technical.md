# Runtime Mechanism and Legacy Migration

Supports Sony ZV-E10 first generation FW 2.02 (`30110_05.2025031501`) and FW 2.03 (`30110_06.2026060501`). FW 2.02 and 2.03 `CautionConfig.so`, `libbackup.so`, `libWlanResource.so`, and `viewUnified2.so` are byte-for-byte identical; only `libObj.so` differs (the installer verifies its SHA-256 separately by version; the plugin does not modify `libObj.so` at runtime). Existing Min SS and 5 GHz features have real-camera records on both firmware versions. The two-page Exposure layout and "Add Item" fixes have both passed ARM emulation on both versions. Real-camera 2.02 confirmed cold boot shows 12 pages and successfully adds "My Menu" items.

## Multi-Frame NR

`mfnr=0` or omitting the key disables it. Setting `1` enables it independently, without needing `exposure=1`. The initialization entry is shared with the Exposure feature; Tab 1 expansion only runs when Exposure is enabled. MFNR does not read or write Backup, and does not modify the stock libraries on disk.

1. Verify process, firmware, mappings, and stock initialization entry bytes. Check the ISO root node `+0x10E7D54` and MFNR node `+0x10FEAB4` vtables are `+0xFB2798` and `+0xFACB80` respectively. Offsets are relative to `CautionConfig.so`.
2. Handle only the 34-item TypeRK array `+0x10A280C` and the MFNR with a 40-item subtable. If existing nodes, mismatched signatures, or unknown layouts are found, do not insert duplicates.
3. Before stock ISO init, insert MFNR at the head of the private array, shifting the original 34 items. The background thread falls back only when ISO has not yet initialized. Stock recursive initialization establishes parent links, order, and serial numbers, avoiding misalignment between bottom ISO and left-side icons.

Both firmware versions offline-check symbols against stock recursive initialization. The owner cold-booted a 2.03 experimental build on 2026-12-13, confirming Chinese titles and icons, consistent secondary ISO values, and four-frame composite JPEG at high ISO on a single shot. 2.02 has not undergone real-camera MFNR acceptance.

## Runtime Mechanism

The dynamic loader reads `/setting/zvm/libzvm_preload.so` from `/etc/ld.so.preload`. The ARM EABI `DT_INIT` entry first checks the exact process name and version, then reads `/setting/zvm/zvm.cfg`. An empty or invalid configuration disables all features. When enabled, it checks `/proc/self/maps` and original target bytes, uses trampolines in anonymous memory to preserve original function entry points, restores page protection and synchronizes the instruction cache when writing. All runtime state is in-process; diagnostics write to `/tmp/zvm_mod.log`.

| Location (ELF VMA) | Static Check and Purpose |
| --- | --- |
| `CautionConfig.so+0xb8e83c` | `CmnViewSettingNode::init`, gated by `2d e9 f0 4f 87 b0 00 af 99 46 00 23`. The first four-byte instruction is executed by the trampoline. |
| `CautionConfig.so+0xfaba58` | Read slot `+0xf0` of the base class vtable. Check relocated `getSubNode` (Thumb pointer `+0xb8e7dd`), adjacent three slots, and private writable load segment, then atomically replace this slot. The stock getter's instructions remain unchanged. |
| `CautionConfig.so+0x10e81b4` | Min SS menu node, vtable `+0xfab968`, properties `+0x1110178`. |
| `CautionConfig.so+0x10e8e10` | Spot Metering Link node, vtable `+0xfab968`, properties `+0x10f069c`, defaults `CentralFixed` / `LinkToFocusPoint` two items. |
| `CautionConfig.so+0x10eb110` | AEL with Shutter, object vptr `+0xfb2c28` (`_ZTV29CmnViewSettingNodeAelWShutter+8`), properties `+0x110b574`, defaults `Auto` / `On` / `Off` three items. |
| `CautionConfig.so+0x10ea8c8` | Exposure Standard Adjustment, vtable `+0xfab968`, properties `+0x11275a4`, default subpage `+0x11196e4`, containing 5 metering calibration items. |
| `CautionConfig.so+0x10ea7d8` / `+0x10e7d54` / `+0x10e818c` / `+0x10ea328` / `+0x10ec0b0` | Exposure Compensation, ISO, Metering Mode, Face Priority, Exposure Step. |
| `viewUnified2.so+0xc2ad78` | Tab 1's 11-pointer page table; index 5 = `0xdb1df8` (6/11 Exposure), index 6 = `0xdb036c` (7/11 Flash). The 12th slot `+0xc2ada4` belongs to the adjacent `SetupUSBConnection` array — **must not be appended in place**. |
| `viewUnified2.so+0xc2b644` | Stock 6/11 Exposure page's 5-row children array, in order: Exposure Compensation, ISO, Metering Mode, Face Priority, Exposure Step. |
| `CautionConfig.so+0xd778e4` | Band menu selection byte within the first PT_LOAD, file offset matches VMA. Check the 24-byte window; accept `20` or `1b` here, hot-change `20` to `1b`. |
| `libbackup.so+0x1204` | `Backup_read`, gated by `80 b5 84 b0 02 af 07 f1 08 03 4f f0 ff 32`. The trampoline executes two original instructions; transparent calls use the full original function. |
| `viewUnified2.so+0x764de0` | Band attribute determination via PLT call `_ZN13BackupManager9Bkup_ReadEiPv`. This function is located at `libObj.so+0x168320`, then calls `Backup_read` via PLT. |
| `libWlanResource.so+0x68c0` | GO and STA branches select different attribute IDs, both funneling into this `Backup_read@plt` call. |

**Two-page Exposure.** After enabling `exposure=1`, the early path identifies the Tab 1 page table owner when stock `init` is entered, checking `children == viewUnified2+0xc2ad78`, `count == 11`, `children[5] == +0xdb1df8`, `children[6] == +0xdb036c`. The plugin constructs a new **12-pointer page table** in its own static memory: retains original 0..5, inserts the newly created "Exposure 2" page at index 6, and shifts original index 6..10 to 7..11 (original 7/11 Flash becomes 8/12). The new 7/12 page reuses the stock 6/11 page's vtable, properties (title), and base class initialization path; its children are Exposure Step `0x10ec0b0`, AEL with Shutter `0x10eb110`, and Exposure Standard Adjustment `0x10ea8c8`.

6/12 has six rows: Exposure Compensation, ISO, Min SS, Metering Mode, Face Priority, Spot Metering Point. Exposure Step moves to the new 7/12 page. The four new nodes each check address, vtable, and properties before insertion; page expansion only proceeds after all pass.

The early path first lets stock `init` complete the 11-page initialization; after success, it assembles the new layout. If the menu was already built before the preload takes effect, the stock `getSubNode` hook executes the same assembly when reading the owner. Both paths update the owner's `children`/`count` only after 6/12 and 7/12 are ready. The plugin preserves stock rows' and pages' disabled state, updating serial, optional order, and selected item index to new positions. If `viewUnified2.so` loads late, both hooks re-read `/proc/self/maps` on first access to a node with matching page count. Runtime logs report gate and patch failures.

Min SS "My Menu" registration ID is `0xFC`. The plugin copies the stock attribute table into memory and adds attribute 41 for this node; the camera uses the stock flow to save user-added entries. Spot Metering Point, AEL with Shutter, and Exposure Standard Adjustment use existing stock IDs. Cursor restore checks group number and row number; if the restore hook cannot be prepared, it uses the first list item.

**Page expansion failure handling.** If stock `init` fails, its return value and the 11-page layout are retained. If two-page expansion verification, initialization, or "Add Item" protection fails during installation, the stock Exposure menu is retained. Post-initialization failures restore affected nodes, option fields, and pointers. Pre-checks skip page expansion when encountering shared or already-held-by-other-menus options, to avoid stock initialization copying or taking over those nodes.

FW 2.02 `viewUnified2.so+0x3019dc` calls `CmnViewSettingNode::initSettingNode` (`CautionConfig.so+0xb8dffa`) on the settings menu path. It dispatches `init` via vtable `+0xf8`. `CautionConfig.so+0x10e81b4` (Min SS menu node) is constructed by the base class `CmnViewSettingNode`, its vtable is the base class vtable `CautionConfig.so+0xfab968`, and `+0xf8` slot resolves to `+0xb8e83d`. The attribute object is at `+0x1110178`; the option array is filled by stock child node selection logic after the constructor. The plugin only hooks nodes already constructed and containing options.

Real-camera 2.02 diagnostics confirmed the runtime 6/11 "Exposure" page node at `viewUnified2.so+0xdb1df8` (`children = viewUnified2.so+0xc2b644`), stock being **5 rows** (first three in order: Exposure Compensation, ISO, Metering Mode). Min SS menu insertion, A-mode ISO AUTO shutter control, legacy 5 GHz restoration, pure in-memory 5 GHz band menu and hotspot transfer, and coexistence with Custom LUT's preload have all passed real-camera 2.02 verification.

**5 GHz.** During `DT_INIT`, only the already-mapped `libbackup.so` read trampoline is installed, to avoid background threads overwriting the two-16-bit-instruction entry. Only after the band menu byte update succeeds does the trampoline forge a single-byte read result for three IDs: `0x01071c54` gets `01`, `0x00a5000b` and `0x00a5000c` get the configured B/C values. B/C are stock NVRAM numbers selected by GO and STA respectively. Defaults are 2 and 22 (decimal), corresponding to previously verified configurations in mainland China. Other IDs and null output pointers continue through stock code.

If `CautionConfig` loads late, a wait thread polls at 50 ms intervals for up to about 5 seconds. It only handles the `CautionConfig` gate and hook. If reading or menu initialization occurred between mapping and probing, the first round may use stale results. ARM emulation covers late discovery and timeout, but cannot establish Sony boot timing or cross-core instruction cache guarantees. If boot anomalies occur, first exit and roll back this project's preload line.

**Verification scope.** ARM emulation covers 6/12 six rows, 7/12 three rows, 8/12 original Flash page, early `init` and late `lookup` paths, and "Add Item" cursor restore and out-of-bounds handling. Real-camera 2.02 confirmed four unlock entries can be added and removed; after power cycle and battery-removal cold boot, state is consistent; valid non-first item cursor can be restored. Real-camera operation see [Verification Checklist](first-test.md).

## Installation and Coexistence

Before installation, fully SHA-256 verify the relevant 2.02 libraries, check version and Backup attributes. The installer pushes small blocks through the toolkit's single-session request queue, submitting after target file hash verification. Configuration and libraries are written first, then the preload line is appended. Uninstall removes only that standalone line, retaining configuration, libraries, and backups under `/setting/zvm/`. Custom LUT's files, menus, and patch addresses are outside this project's modification scope. During installation or uninstallation, pause other tools' editing of preload.

When recovering from WBI warm boot, the original process may skip new loading steps. For acceptance, use the existing verified cold boot process and check `dmesg` for `WARMBOOT` source. The installer does not modify WBI. [WBI Guide](../../ZV-E10-5GHz-WiFi-Unlock/docs/wbi.zh-CN.md)

## Legacy 5 GHz Migration

1. Use `detect` to check `menu_byte`, full hash, and three Backup values. Known full hashes directly locate `20` or `1b`. For unknown hashes, a read-only session reports empty values; a writable session uses BusyBox `hexdump` to read one byte. By default, compare against the observed `00/09/09`; for diagnostics, `--factory-backup` can specify same-camera original values.
2. First verify the same-camera original snapshot before changes. Organize the three original values into a JSON object, e.g., `{"0x01071c54":"00","0x00a5000b":"09","0x00a5000c":"09"}` — only use this if the original machine was verified as this group. After owner confirmation, run the following commands with an authorized session. `--legacy-helper` can be omitted if only attributes changed.

   ```text
   python -B tools/install.py restore-legacy-5g --session-dir SESSION --toolkit-client CLIENT --factory-backup FACTORY.json --legacy-helper PATH/restore.arm --confirm-legacy-restore
   ```

3. If the disk byte is a known legacy patch version, use the legacy project's `tools/restore.arm`; the session must include `--allow-usr-remount`. The installer checks the full library and helper hashes, temporarily remounts `/usr` writable only in standalone migration operations, restores 1 byte and re-verifies the full stock hash, then restores read-only mount. Afterwards, restore the three attributes via the toolkit's original-value comparison, snapshot, save, and read-back protocol. Finally verify all values again.

4. If the request result is uncertain, retain the session-generated attribute snapshot and maintenance lock. First read-only check current bytes, file hashes, mount modes, and the three attributes; confirm how far the process has completed before deciding how to proceed.
