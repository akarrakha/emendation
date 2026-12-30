# Sony ZV-E10 原生 FTP 传输：固件分析与零系统盘修改架构

[English](ftp-architecture.md) · 简体中文

本文记录针对第一代 **Sony ZV-E10（FW 2.02 / 2.03）** 原生 FTP 传输功能的固件逆向分析、ABI 兼容性核对以及基于 `ZV-E10-Mods` 的零系统盘修改侧载架构设计。

---

## 1. 背景与核心发现

此前对 ZV-E10 的初步排查仅按文件名搜索 `*ftp*`，由于 `/usr/lib` 中未见独立 FTP 模块而误判原厂已彻底移除 FTP 栈。进一步对 ZV-E10 2.02 / 2.03 固件二进制与根分区进行系统级分析后确认，**索尼在 ZV-E10 固件中保留了完整的原厂 FTP 上层逻辑、UI、菜单与底层网络运行环境**：

- **逻辑层（`libObj.so`）**：完整保留 `ObjFtpClient`（`ObjFtpClient_Create / Init / RegisterCommand`）、`ObjFtpClientInfraFtpClient`、`ObjFtpClientInfraCertificate` 及 `ModelFtpSetting / Connect / Select`（共 181 项 FTP 符号/字符串）。
- **界面层（`viewUnified2.so` / `viewUnified4.so`）**：完整保留 `FTP1`–`FTP9` 九槽位、`ViewFtpSettingTransfer`、`ViewFtpTransfer`、`ViewFtpServer`、`CmnViewFtpUtil` 以及回放选图上传视图 `ViewSendSelected4IndexFtp` / `ViewSendSelected4SingleFtp`。
- **菜单层（`CautionConfig.so`）**：完整保留 `cmnViewSettingNodeRootFtpTransferFunc`（含 3 页子菜单：FTP 功能开关、9 槽位配置、自动边拍边传、RAW/JPEG 传输选择、传输结果等）及自定义键 `FTPExecution`。
- **系统动态模块注册表（`/usr/lib/libIMDB.so`）**：仍原样保留 `libInfraFtpClient.so`（`InfraFtpClient_Init / Exit`）与 `libInfraCertificate.so`（`InfraCertificate_Init / Exit`）的模块加载条目。
- **网络与加密底座（`/lib`、`/usr/lib`）**：ZV-E10 2.02 / 2.03 原厂已自带 `libcurl.so.4.8.0`、`libssh2.so.1.0.1`、`libssl.so.3`、`libcrypto.so.3`（OpenSSL 3.0）以及 `/lib/libnss_dns.so.2`（DNS 解析后端）。

与社区 ZV-1（FW 2.01）缺失 5 个库的情况不同，**ZV-E10 2.02 / 2.03 真正缺失的仅 2 个原生模块（合计约 144 KB）**：
- `libInfraFtpClient.so`
- `libInfraCertificate.so`

---

## 2. 供体固件选型与 ABI 逐项比对

由于 ZV-E10 2.02（2025）与 2.03（2026）均已升级至 **OpenSSL 3.0 + `libcurl.so.4.8.0`**，因此不沿用 2021 年代老固件（如 a7 III 4.01 / a7C 2.00），而是选用同期安全更新的 **Sony ILCE-7C（A7C）FW 2.03** 作为同代参考供体。

### 2.1 六大底层运行库逐字节比对（ZV-E10 2.03 vs A7C 2.03）

| 底层库 | ZV-E10 2.03 SHA-256（前 16 位） | A7C 2.03 SHA-256（前 16 位） | 比对结果 |
| --- | --- | --- | --- |
| `libcurl.so.4.8.0` | `29d175a62735f314` | `29d175a62735f314` | 逐字节一致 |
| `libssh2.so.1.0.1` | `5d41a01a63dfdfd4` | `5d41a01a63dfdfd4` | 逐字节一致 |
| `libssl.so.3` | `54bed6880497fa36` | `54bed6880497fa36` | 逐字节一致 |
| `libcrypto.so.3` | `05494ded7a28f423` | `05494ded7a28f423` | 逐字节一致 |
| `libnss_dns-2.11.2.so` | `7d5b7b4b54b50cb4` | `7d5b7b4b54b50cb4` | 逐字节一致 |
| `libresolv-2.11.2.so` | `2918180f750d69ba` | `2918180f750d69ba` | 逐字节一致 |

### 2.2 缺失双库的动态依赖核查

对 A7C 2.03 提取出的两个模块进行 ELF `DT_NEEDED` 与符号核对：

- **`libInfraFtpClient.so`（`131,940 B`）**：全部 **12/12** 个 `DT_NEEDED` 依赖（`libInfraFsys.so`、`libNetContUtil.so`、`libcurl.so.4`、`libssl.so.3`、`libcrypto.so.3` 及标准运行库）均原生存在于 ZV-E10 2.03，包括索尼自定义 `libcurl` 导出符号（如 `curl_easy_get_remainsize_in_uploadbuff`）。
- **`libInfraCertificate.so`（`12,532 B`）**：全部 **7/7** 个 `DT_NEEDED` 依赖均原生存在于 ZV-E10 2.03，导出 `InfraCertificate_Init` / `InfraCertificate_Exit`，与 `libIMDB.so` 注册表完全对应。

---

## 3. 零系统盘修改架构（纯内存 Hook + `/setting/` 侧载）

基于 `ZV-E10-Mods` 现有的 `/etc/ld.so.preload` 架构，整个 FTP 解锁方案无需改写 `/usr/lib` 中的任何原厂 `.so`，也无需修改 `Backup.bin`，所有运行时改造均在内存中完成：

```text
im.elf (主进程，已加载 libzvm_preload.so)
  ├─ 1. dlopen GOT 拦截 (0x000151dc，FW 2.02 / 2.03 逐字节一致)
  │     libInfraFtpClient.so   ──► /setting/zvm/ftp/libInfraFtpClient.so
  │     libInfraCertificate.so ──► /setting/zvm/ftp/libInfraCertificate.so
  ├─ 2. DmmInfo 自动兜底 GOT Hook (libInfraFtpClient.so +0x276e8 / +0x27b90)
  │     原厂 DMM 优先；若失败自动回退至匿名 mmap (1 MiB) 并在析构时 munmap，零修改供体库
  ├─ 3. libObj.so 延迟初始化 Hook (+0x36817c，FW 2.02 / 2.03 同偏移)
  │     检查 ObjFtpClient +0x4c / +0x54，按需初始化 InfraFtpClient 与 InfraCertificate
  └─ 4. CautionConfig / viewUnified2 菜单树接入
        网络 Tab 1/2 (rows +0x00c2dbbc) 第 3 行接入 cmnViewSettingNodeRootFtpTransferFunc (+0x010ec178)
        原第 6 行 BluetoothSetting 顺移至 Tab 2/2 (rows +0x00c3092c) 第 1 行；FTP 3 子页通过 0x56 (A7C) 选用 2+3+3 纯 Wi-Fi 布局
```

### 关键地址与门禁摘要（FW 2.02 & 2.03 全偏移通用）

| 目标模块 | 偏移 / 地址（ELF VMA） | 用途与安全门禁 |
| --- | --- | --- |
| `/usr/bin/im.elf` | PLT `0x00009108` / GOT `0x000151dc` | 非 PIE 主进程（FW 2.02 与 2.03 逐字节一致）；经 12 字节 PLT 与 `libdl-2.11.2.so + 0xbb0`（2.02/2.03 逐字节一致）签名门禁后接管 `dlopen` GOT 槽，避免 lazy binding 冲突。 |
| `libInfraFtpClient.so` | C1 `+0x0001b44e` / D1 `+0x0001b542`；GOT `+0x000276e8` / `+0x00027b90` | 经 12 字节函数入口签名校验后接管 4 字节对齐的 `.got.plt` 槽；原厂 DMM 成功时零干涉，失败时自动回退匿名 `mmap` 并在析构时 `munmap`，无需给供体库打磁盘补丁。 |
| `libObj.so` | `+0x0036817c` | `ObjFtpClient` 初始化入口（FW 2.02 与 2.03 前 32 字节完全一致）；4 字节 `B.W` 跳板 + 纯 C 延迟初始化，不占用 code cave。 |
| `viewUnified2.so` | Tab 3 页表（Page 1 rows `+0x00c2dbbc` / Page 2 rows `+0x00c3092c`） | 网络 Tab 两页 6 项结构；纯内存按 A7C 原厂顺序在第 1 页第 3 行插入「FTP 传输功能」，原「蓝牙设置」重挂至第 2 页第 1 行，零替换原厂项。 |
| `CautionConfig.so` | `+0x010ec178`（properties `+0x011fe860`）；`FtpTransferFuncpage1/2/3`（`0xd76369` / `0xd7645d` / `0xd76539`） | 原厂 `cmnViewSettingNodeRootFtpTransferFunc` 根节点（自带 35 国标题及「我的菜单」ID `0xc2`）；通过 `Bkup_Read` GOT 拦截返回 `0x56` 选用 2+3+3 无有线网口纯净子页，并补齐回放/照相/电影自定义键的 `FTPExecution` 入口。 |

### 与原有功能的协同
- **5 GHz Wi-Fi（`wifi_5g=1`）**：原生 FTP 与已解锁的 5 GHz Wi-Fi 天然互补，可提供高速无线传图体验。
- **无痕回退**：配置开关关闭（`ftp=0`）或移除 `/setting/zvm/ftp/` 后冷启动即完全恢复原厂行为。

---

## 4. 实机与离线验证及合规原则

- **FW 2.03 实机验证通过**：已在第一代 Sony ZV-E10（FW 2.03，`30110_06.2026060501`）完成全流程实机验证：
  1. 原厂 DMM 原生分配成功（未触发回退 `mmap`），Wi-Fi 正常连接 FTP 服务器；
  2. 拍摄自动传输全尺寸 JPEG（约 4–5 MB/s）与回放自定义键一键传输 RAW（约 9.2 MB/s）均完整校验通过；
  3. 网络菜单 1/2 & 2/2 顺序、2+3+3 纯净子菜单、回放左上角绿标与右上角白色 `FTP` 图标以及全部自定义键入口均已实机核验（FW 2.02 为离线仿真验证）。
- **ARM 仿真验证**：`libzvm_preload.so`（0 relocation、0 `DT_NEEDED`）在 Unicorn ARM 环境中通过全部 5 项 FTP 链路测试、31 项既有回归测试以及全部自定义键 / Fn 菜单 6 行页规审计。
- **版权与分发原则**：本仓库不收录、不分发任何索尼专有固件或 `.so` 二进制文件。用户通过 `tools/extract_ftp_libs.py` 从索尼官方公开升级包本地提取并完成 SHA-256 校验，再用 `tools/install.py --ftp-libs-dir` 侧载至 `/setting/zvm/ftp/`。
- **参考致谢**：思路受社区针对 ZV-1 的原生 FTP 探索项目（`ZAKE-Z/sony-zv1-ftp-unlock`）启发，并结合 ZV-E10 的 `LD_PRELOAD` 纯内存架构进行了重新设计。
