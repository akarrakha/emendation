# ZV-E10 2.02 First Test Checklist

The following items are for the owner to arrange first testing. Record system version, boot method, configuration, logs, menu photos, and original JPEGs.

1. **Baseline and restore.** Verify system version `30110_05.2025031501`, original backup, `detect` output, and current preload text. Keep Custom LUT's original preload line. For detected legacy 5 GHz changes, let the owner decide how to handle migration. Keep the normal service enablement path and the standalone ZVM removal path available. First start with both features disabled, then confirm the camera and Custom LUT work normally.

2. **Two-page Exposure layout.** Set only `exposure=1`, close the service session, and cold boot. Enter Tab 1 (first main category). Check that Tab 1 shows **12 pages**, and that the original 7/11 Flash page has become **8/12**. If it still shows the stock 11 pages, check `/tmp/zvm_mod.log` for the failure reason.

3. **Exposure pages and "Add Item".** Check 6/12's six rows and 7/12's three rows. Add Min SS, Spot Metering Link, AEL with Shutter, and Exposure Standard Adjustment to "My Menu", then open each one individually after cold boot. Delete the added shortcut items, then cold boot again and check the deletion results. Compare stock entries using the Exposure Step moved to 7/12 as reference. Also, in "Add Item", stay on a valid non-first item, exit and reopen, and check the restore position.

4. **A-mode Auto Exposure.** A mode, ISO AUTO, fixed aperture, same lighting; leave headroom for the ISO upper limit. Compare multiple original JPEGs with fixed Min SS `1/60` vs `1/250`, then switch back to `1/60`. Check EXIF exposure time and ISO to confirm changes follow the setting and are reproducible. Also record behavior when ISO hits the upper limit in very dark scenes.

5. **New metering items.** Switch Spot Metering Point to `LinkToFocusPoint` and move the focus point, observing whether the spot metering area/exposure follows; switch AEL with Shutter between `Auto/On/Off` and check AEL behavior; switch between Multi/Center/Spot/Average/Highlight in Exposure Standard Adjustment and record metering deviations. Repeat cold boot to confirm settings are saved.

6. **5 GHz menu and hotspot.** Enable only `wifi_5g=1` and select appropriate B/C for the region. After cold boot, observe the 2.4/5 GHz band items. Switch to 5 GHz direct hotspot, use a client to check actual frequency or channel, and verify connection and transmission. Then switch back to 2.4 GHz; if checking C is needed, connect to another supported wireless access point as STA and test. Check logs and the NVRAM number used by the driver along the path; verify the persistent Backup three items and CautionConfig hash match this round's baseline.

7. **Coexistence and rollback.** After both features pass individually, enable both together, keeping both preload lines. Verify Custom LUT menu, preview, and original JPEG item by item, while re-testing the two Exposure pages and the 5 GHz hotspot. Record cold boot and WBI warm restore separately; use the `WARMBOOT` flag to distinguish them. Finally, use `uninstall` to verify only the ZVM line is removed; after cold boot, re-check Custom LUT and this round's baseline.
