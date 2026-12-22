# 理光 GR 相机 Windows 控制与导图 Skill（`ricoh-gr`）

[English](./README.md) | **简体中文**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows)](https://github.com/fightZy/ricoh-gr-skill)
[![Cameras](https://img.shields.io/badge/Cameras-Ricoh%20GR%20IV%20%7C%20GR%20III%20%7C%20GR%20IIIx-111111)](https://github.com/fightZy/ricoh-gr-skill)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Antigravity%20%7C%20Claude%20Code%20%7C%20Codex-6E40C9)](https://skills.sh/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

面向 **Windows 10/11** 的开源 **AI Agent Skill** 与自动化工具集，用于在电脑上直接连接并操作 **理光 Ricoh GR 系列相机（GR IV / GR III / GR IIIx）**：

- **免线蓝牙唤醒 + Wi-Fi 批量导图**：蓝牙自动读取相机 Wi-Fi SSID 与密码（无需翻菜单找密码）-> 远程拉起相机 5 GHz / 2.4 GHz 热点 -> 电脑自动连接 -> 通过本地 HTTP 接口（`http://192.168.0.1/v1/photos`）批量下载无损原图，导出后自动关热点省电
- **USB 数据线高速 MTP 导图**：只读批量导出 JPG / DNG RAW / MOV 原片，自动处理 PowerShell `-STA` 线程模型，逐文件严格校验字节大小
- **Windows 11 蓝牙 `live-capture` 长连接桥接**：彻底解决 Win11 新配对 BLE 约 10 秒断链及重连 0.3 秒报错（`ERROR_CANCELLED`）问题
- **GR IV 自定义滤镜 `Custom 1–3` 读写**（固件 v1.04+）：实机验证的 56 字节 TLV 协议写入与逐字节回读校验（`ALL_VERIFIED=True`）
- **远程拍摄参数配置（配合 `U1–U3` 档位保存）与一键同步相机时间**

---

## 解决了哪些真实痛点？

| 常见问题 | 本 Skill 的解决方案 |
| :--- | :--- |
| **Win11 蓝牙配对 10 秒后自动断开、重连秒断** | 采用 `live-capture` 流程：先清旧配对、后台启动守护进程，在新配对窗口瞬间锁住 L3 认证 `GattSession` 保持连接不断开。 |
| **GR IV 相机菜单里找不到 Wi-Fi 密码** | 蓝牙桥接直接从 GATT `WLAN_SVC` 自动读取 `wlan_ssid` 和 `wlan_passphrase`，并支持远程一键开关相机热点。 |
| **本机代理软件（Clash / v2ray 等）拦截 `192.168.0.1`** | `gr_wifi_export.py` 强制绕过系统 HTTP 代理（`ProxyHandler({})`），直连相机局域网接口。 |
| **担心电脑连相机 Wi-Fi 后断网** | `net-check` 会先检查系统默认路由（`0.0.0.0/0`）：台式机/有线网用户用空闲 Wi-Fi 网卡连相机**全程不断网**；纯 Wi-Fi 笔记本会提前收到提示。 |
| **中英文系统网卡名与 WPA3/WPA2 协议差异** | 自动识别 Windows 无线网卡名（`WLAN` / `Wi-Fi`），扫描广播自动匹配 **WPA3-Personal（GR IV）** 或 **WPA2-Personal（GR III/IIIx）**，强制设为 `manual` 手动连接模式，不会劫持日常 Wi-Fi。 |
| **PowerShell 7（MTA）下 Shell MTP 拷贝异常** | `gr_usb_export.ps1` 自动切换 `powershell.exe -STA`，按 MTP `System.Size` 逐文件校验，卡顿自动切单文件重试，重名自动保留子目录，永不删除相机原文件。 |

---

## 真机实测数据

已在 **RICOH GR IV（固件 v1.21）+ Windows 11** 全链路实测通过（USB MTP、标准 BLE 拍摄/WLAN/时间同步与 HTTP `/v1/*` 导图同样适用于 **GR III / GR IIIx**）：

- **USB MTP 导出（`gr_usb_export.ps1`）**：实测 **30–35 MB/s**（245 个文件 / 3,150.85 MB 耗时 92 秒完成并 100% 字节校验通过）。
- **蓝牙唤醒 + 5 GHz Wi-Fi 导出（`gr_wifi_export.py`）**：GR IV 5 GHz Wi-Fi 6（`802.11ax` / `WPA3-Personal` / 600 Mbps 链路）实测原图下载 **12.8 MB/s**，与 USB 导出原图 **SHA-256 哈希逐字节完全一致**；支持内置存储 `in` 与 `sd1` 存储卡、按 EXIF 日期筛选与增量跳过。
- **GR IV `Custom 1–3` 滤镜配方（`gr_ble_ctl.py`）**：已真机验证 `Standard (0)`、`Positive Film (6)`、`Negative Film (13)`、`Cinema (Yellow) (14)` 完整参数表，并提供 `calibrate-first` 只读校准流程以安全扩展其余基础滤镜。

---

## 安装方式

### 方式一：使用 `skills` CLI 一键安装（推荐）

```bash
npx skills add fightZy/ricoh-gr-skill
```

### 方式二：直接 `git clone` 到 Agent Skills 目录

- **Antigravity / Gemini CLI**：
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.gemini\config\skills\ricoh-gr"
  ```
- **Claude Code**：
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.claude\skills\ricoh-gr"
  ```
- **Codex / 通用 `.agents` 目录**：
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.agents\skills\ricoh-gr"
  ```

### 环境要求

- **系统**：Windows 10 / 11，预装 PowerShell 与 Python 3.10+
- **Python 依赖**：首次运行 `scripts/ensure_venv.ps1` 时自动在独立虚拟环境（`%LOCALAPPDATA%\ricoh-gr-skill\venv`）安装 `bleak` 与 WinRT 绑定；`gr_wifi_export.py` 和 `gr_usb_*.ps1` 无需任何第三方依赖。

---

## 使用示例（直接对 AI 助手说话）

安装后可直接输入 `/ricoh-gr` 或用自然语言下达指令：

- 「帮我连上理光 GR 相机，把照片导出到 `D:\相册\2026-12-22`」
- 「免插线，用蓝牙拉起 GR IV 的 Wi-Fi，把今天拍的 JPG 照片导出来」
- 「读取我现在相机里的 Custom 1–3 滤镜，帮我在 Custom 2 写一套柔和人像配方」
- 「把理光 GR 相机的时间同步成电脑当前时间」
- 「帮我按扫街、人像、夜景闪光灯三个场景配置 U1/U2/U3 参数」

---

## 命令行快速参考

所有脚本位于 [`scripts/`](./scripts) 目录：

```powershell
# 1. USB MTP 设备检测与只读导图
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\gr_usb_check.ps1 -IncludeHistory
powershell -NoProfile -ExecutionPolicy Bypass -STA -File .\scripts\gr_usb_export.ps1 -ListOnly
powershell -NoProfile -ExecutionPolicy Bypass -STA -File .\scripts\gr_usb_export.ps1 -DestDir "D:\Photos\GR"

# 2. 初始化独立 Python 环境并启动蓝牙 live-capture 监听
$py = powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\ensure_venv.ps1
& $py .\scripts\gr_ble_bridge.py unpair
& $py .\scripts\gr_ble_bridge.py daemon --state-dir ".\state"

# 3. 蓝牙配对成功后：无线自动开热点、连 Wi-Fi 并导图
& $py .\scripts\gr_wifi_export.py net-check
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" wlan --mode on
& $py .\scripts\gr_wifi_export.py connect --state-dir ".\state"
& $py .\scripts\gr_wifi_export.py info
& $py .\scripts\gr_wifi_export.py export --dest "D:\Photos\GR" --ext .jpg,.dng --skip-existing
& $py .\scripts\gr_wifi_export.py disconnect
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" wlan --mode off

# 4. 读取/写入 GR IV Custom 1-3 配方与同步相机时间
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" read
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" sync-time

# 5. 收尾退出（释放相机唯一的蓝牙客户端槽位）
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" quit
```

---

## 仓库目录结构

```text
ricoh-gr-skill/
├── SKILL.md                       # Agent Skill 入口与多分支执行手册
├── README.md                      # 英文文档
├── README.zh-CN.md                # 简体中文文档
├── LICENSE                        # MIT 开源协议
├── references/
│   ├── ble-protocol.md            # BLE GATT UUID、56B TLV 协议、WLAN 控制与 HTTP /v1 接口
│   ├── usb-and-firmware.md        # USB MTP 导图机制、固件升级与 U1-U3 / Custom 1-3 区别
│   └── recipes.md                 # GR IV 色彩倾向、机顶闪光灯思路与参考配方包
└── scripts/
    ├── ensure_venv.ps1            # 独立 Python 虚拟环境初始化（bleak + WinRT）
    ├── gr_usb_check.ps1           # 只读 USB MTP / WPD / PnP 硬件诊断
    ├── gr_usb_export.ps1          # 支持自动 -STA 切换与字节校验的 USB 导图脚本
    ├── gr_ble_bridge.py           # Windows WinRT 蓝牙 live-capture 长连接守护进程
    ├── gr_ble_ctl.py              # 蓝牙控制 CLI（read/wlan/read-uuid/set-custom/set-shooting/sync-time/quit）
    └── gr_wifi_export.py          # 自动绕代理的 Wi-Fi 连接与 HTTP 照片导出工具
```

---

## 关键词

理光 GR、理光 GR IV、理光 GR4、理光 GR III、理光 GR3、理光 GR3x、GR WORLD、理光相机导出照片、Windows 无线导图、蓝牙唤醒 Wi-Fi、理光 HTTP API、`/v1/photos`、蓝牙 BLE GATT、USB MTP 导图、理光滤镜配方、正片、负片、电影黄、Custom 1-3、U1 U2 U3 设置、AI Agent Skill、Antigravity Skill、Claude Code Skill、Codex Skill、`npx skills`。

## 开源协议

[MIT](./LICENSE)
