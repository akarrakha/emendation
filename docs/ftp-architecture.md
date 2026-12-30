# Sony ZV-E10 Native FTP Transfer: Firmware Analysis & Zero-System-Write Architecture

[简体中文](ftp-architecture.zh-CN.md) · English

This document summarizes the firmware reverse-engineering findings, ABI compatibility checks, and zero-system-write sideloading architecture for enabling native FTP transfer on the first-generation **Sony ZV-E10 (FW 2.02 / 2.03)** within `ZV-E10-Mods`.

---

## 1. Background & Key Findings

An earlier filename-only scan (`*ftp*`) under `/usr/lib` returned empty, initially suggesting that Sony had stripped the entire FTP stack from the ZV-E10. Deeper binary and rootfs inspection of ZV-E10 FW 2.02 / 2.03 revealed the opposite—**Sony left the complete upper-layer FTP framework, UI, menus, and networking runtime intact**:

- **Logic layer (`libObj.so`)**: Retains `ObjFtpClient` (`ObjFtpClient_Create / Init / RegisterCommand`), `ObjFtpClientInfraFtpClient`, `ObjFtpClientInfraCertificate`, and `ModelFtpSetting / Connect / Select` (181 FTP symbols/strings).
- **UI layer (`viewUnified2.so` / `viewUnified4.so`)**: Retains the nine server slots (`FTP1`–`FTP9`), `ViewFtpSettingTransfer`, `ViewFtpTransfer`, `ViewFtpServer`, `CmnViewFtpUtil`, and playback selection views (`ViewSendSelected4IndexFtp` / `ViewSendSelected4SingleFtp`).
- **Menu layer (`CautionConfig.so`)**: Retains `cmnViewSettingNodeRootFtpTransferFunc` (3 sub-pages covering FTP Function, 9-slot Server Settings, Auto Transfer, RAW/JPEG target selection, and Transfer Result) plus custom-key `FTPExecution`.
- **Dynamic module registry (`/usr/lib/libIMDB.so`)**: Still registers `libInfraFtpClient.so` (`InfraFtpClient_Init / Exit`) and `libInfraCertificate.so` (`InfraCertificate_Init / Exit`).
- **Networking & crypto runtime (`/lib`, `/usr/lib`)**: ZV-E10 2.02 / 2.03 already ship with `libcurl.so.4.8.0`, `libssh2.so.1.0.1`, `libssl.so.3`, `libcrypto.so.3` (OpenSSL 3.0), and `/lib/libnss_dns.so.2`.

Unlike the ZV-1 (FW 2.01), which lacked five libraries including DNS resolution, **ZV-E10 2.02 / 2.03 are missing only two native modules (~144 KB total)**:
- `libInfraFtpClient.so`
- `libInfraCertificate.so`

---

## 2. Donor Firmware Selection & ABI Verification

Because both ZV-E10 2.02 (2025) and 2.03 (2026) run on **OpenSSL 3.0 + `libcurl.so.4.8.0`**, older 2021 donor firmware (such as a7 III 4.01 / a7C 2.00) is not ABI-aligned. Instead, the peer security-update release **Sony ILCE-7C (A7C) FW 2.03** matches the exact runtime generation.

### 2.1 Byte-for-Byte Runtime Comparison (ZV-E10 2.03 vs A7C 2.03)

| Runtime Library | ZV-E10 2.03 SHA-256 (prefix) | A7C 2.03 SHA-256 (prefix) | Match |
| --- | --- | --- | --- |
| `libcurl.so.4.8.0` | `29d175a62735f314` | `29d175a62735f314` | Byte-identical |
| `libssh2.so.1.0.1` | `5d41a01a63dfdfd4` | `5d41a01a63dfdfd4` | Byte-identical |
| `libssl.so.3` | `54bed6880497fa36` | `54bed6880497fa36` | Byte-identical |
| `libcrypto.so.3` | `05494ded7a28f423` | `05494ded7a28f423` | Byte-identical |
| `libnss_dns-2.11.2.so` | `7d5b7b4b54b50cb4` | `7d5b7b4b54b50cb4` | Byte-identical |
| `libresolv-2.11.2.so` | `2918180f750d69ba` | `2918180f750d69ba` | Byte-identical |

### 2.2 ELF Dependency Check on the Two Missing Modules

- **`libInfraFtpClient.so` (`131,940 B`)**: All **12/12** `DT_NEEDED` dependencies (`libInfraFsys.so`, `libNetContUtil.so`, `libcurl.so.4`, `libssl.so.3`, `libcrypto.so.3`, and standard runtime libs) are natively present on ZV-E10 2.03, including Sony-specific `libcurl` exports such as `curl_easy_get_remainsize_in_uploadbuff`.
- **`libInfraCertificate.so` (`12,532 B`)**: All **7/7** `DT_NEEDED` dependencies are natively present on ZV-E10 2.03, exporting `InfraCertificate_Init` and `InfraCertificate_Exit` matching `libIMDB.so`.

---

## 3. Zero-System-Write Architecture (In-Memory Hooks + `/setting/` Sideloading)

Leveraging the existing `/etc/ld.so.preload` architecture of `ZV-E10-Mods`, this design leaves `/usr/lib` and `Backup.bin` completely untouched on disk:

```text
im.elf (main process, with libzvm_preload.so preloaded)
  ├─ 1. dlopen GOT redirect (0x000151dc, byte-identical on FW 2.02 & 2.03)
  │     libInfraFtpClient.so   ──► /setting/zvm/ftp/libInfraFtpClient.so
  │     libInfraCertificate.so ──► /setting/zvm/ftp/libInfraCertificate.so
  ├─ 2. DmmInfo fallback GOT hook (libInfraFtpClient.so +0x276e8 / +0x27b90)
  │     Native DMM first; falls back to anonymous mmap (1 MiB) + munmap on failure with zero binary patches
  ├─ 3. libObj.so lazy-init hook (+0x36817c, identical offset on FW 2.02 & 2.03)
  │     Inspects ObjFtpClient +0x4c / +0x54 and initializes InfraFtpClient & InfraCertificate on demand
  └─ 4. CautionConfig / viewUnified2 menu integration
        Inserts cmnViewSettingNodeRootFtpTransferFunc (+0x010ec178) at Network Tab 1/2 row 3 (rows +0x00c2dbbc),
        re-parents BluetoothSetting to Tab 2/2 row 1 (rows +0x00c3092c), and selects 0x56 (A7C) Wi-Fi-only 2+3+3 subpages
```

### Key Offsets & Byte Gates (Identical on FW 2.02 & 2.03)

| Module | Offset / Address (ELF VMA) | Purpose & Gate |
| --- | --- | --- |
| `/usr/bin/im.elf` | PLT `0x00009108` / GOT `0x000151dc` | Non-PIE main binary (byte-identical on FW 2.02 & 2.03); validates 12-byte PLT and `libdl-2.11.2.so + 0xbb0` (byte-identical on 2.02 & 2.03) signatures before replacing the `dlopen` GOT slot, avoiding lazy-binding hazards. |
| `libInfraFtpClient.so` | C1 `+0x0001b44e` / D1 `+0x0001b542`; GOT `+0x000276e8` / `+0x00027b90` | Validates 12-byte entry signatures and hooks the 4-byte-aligned `.got.plt` slots; zero interference when native DMM succeeds, automatic anonymous `mmap` + `munmap` fallback when DMM fails—keeping the donor binary 100% unmodified. |
| `libObj.so` | `+0x0036817c` | `ObjFtpClient` init site (first 32 bytes identical on FW 2.02 and 2.03); 4-byte `B.W` trampoline + C lazy initializer without code caves. |
| `viewUnified2.so` | Tab 3 row arrays (Page 1 `+0x00c2dbbc` / Page 2 `+0x00c3092c`) | Native two-page Network Tab layout; inserts FTP Transfer Function at Page 1/2 row 3 and shifts Bluetooth Settings to Page 2/2 row 1 in OEM A7C order with zero replaced stock items. |
| `CautionConfig.so` | `+0x010ec178` (properties `+0x011fe860`); `FtpTransferFuncpage1/2/3` (`0xd76369` / `0xd7645d` / `0xd76539`) | Native `cmnViewSettingNodeRootFtpTransferFunc` root node (stock 35-language labels, My Menu ID `0xc2`); `Bkup_Read` GOT hook returns `0x56` for clean Wi-Fi-only 2+3+3 subpages and enables playback/still/movie Custom Key `FTPExecution` entries. |

### Synergy & Reversibility
- **Pairs with 5 GHz Wi-Fi (`wifi_5g=1`)**: Combines native 5 GHz throughput with Sony's stock background FTP queue and playback transfer UI.
- **Clean rollback**: Setting `ftp=0` or removing `/setting/zvm/ftp/` restores stock behavior on the next cold boot.

---

## 4. Verification & Distribution Policy

- **Live Hardware Verification (FW 2.03)**: Verified end-to-end on a first-generation Sony ZV-E10 (`30110_06.2026060501`):
  1. Native DMM succeeds directly (without triggering the anonymous `mmap` fallback), connecting over Wi-Fi to an FTP server;
  2. Auto-transfer while shooting (full-size JPEG, ~4–5 MB/s) and playback Custom Key one-button RAW transfer (~9.2 MB/s) verified byte-intact;
  3. OEM A7C Network Tab 1/2 & 2/2 ordering, clean 2+3+3 subpages, native playback status icons, and all Custom Key shortcuts verified on hardware (FW 2.02 has offline Unicorn verification).
- **ARM Emulation Coverage**: The freestanding `libzvm_preload.so` (0 relocations, 0 `DT_NEEDED`) passes all 5 FTP emulation chains, all 31 existing regression tests, and exhaustive 6-row Custom Key / Fn Menu verification.
- **No Sony Binaries Redistributed**: This repository does not host or distribute any Sony firmware or `.so` files. Use `tools/extract_ftp_libs.py` to extract and SHA-256-verify the two modules locally from Sony's public A7C 2.03 updater, then stage them via `tools/install.py --ftp-libs-dir`.
- **Acknowledgements**: Inspired by community native FTP research on the Sony ZV-1 (`ZAKE-Z/sony-zv1-ftp-unlock`), redesigned around the ZV-E10's zero-system-write `LD_PRELOAD` architecture.
