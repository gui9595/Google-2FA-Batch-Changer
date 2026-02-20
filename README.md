# Google 2FA 批量更改工具

<p align="center">
  <strong>� 自动化批量更改 Google 账号 Authenticator 2FA 密钥</strong>
</p>

<p align="center">
  基于 <a href="https://github.com/Leclee/Auto_All_System">Leclee/Auto_All_System</a> 二次开发
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-blue?logo=python" />
  <img src="https://img.shields.io/badge/Playwright-Automation-orange?logo=playwright" />
  <img src="https://img.shields.io/badge/BitBrowser-Required-green" />
</p>

---

## � 功能简介

批量更改 Google 账号的 **Authenticator (TOTP) 2FA 密钥**，适用于需要统一轮换大量 Google 账号 2FA 密钥的场景。

**核心特点：**

- ✅ 全自动操作 — 自动登录 → 导航 2FA 设置 → 更换密钥 → 验证新密钥
- ✅ 分批处理 — 默认每批 10 个账号，避免内存溢出
- ✅ 并发执行 — 默认单线程，可按需调高
- ✅ 断点续传 — 自动跳过已成功的账号，支持多次运行
- ✅ 结果导出 — 自动保存新密钥，导出完整账号文件

> [!IMPORTANT]
> **需要注意的两点：**
> 1. **部分账号可能需要手动干预** — Google 登录时有时会弹出多种验证方式（如手机验证、安全密钥等），脚本可能会点到非 2FA 验证码的选项。此时需要你**手动在浏览器中选择"使用 Authenticator 验证码"**，之后脚本会自动继续执行。
> 2. **账号卡住时直接关闭浏览器即可** — 如果某个账号长时间无响应或卡在某个页面，可以直接在 BitBrowser 中**关闭对应的浏览器窗口**，脚本会自动跳过该账号并继续处理下一个。

---

## 🏗 实现原理

### 整体架构

```
accounts.txt                     batch_change_2fa.py
  (账号文件)                         (入口脚本)
     │                                  │
     ▼                                  ▼
┌──────────┐    WebSocket CDP    ┌──────────────┐
│BitBrowser│◄───────────────────►│  Playwright  │
│ 指纹浏览器 │   连接浏览器实例      │  浏览器自动化  │
└──────────┘                     └──────┬───────┘
                                       │
                          ┌────────────┼────────────┐
                          ▼            ▼            ▼
                    ┌──────────┐ ┌──────────┐ ┌──────────┐
                    │ 自动登录  │ │ 更换2FA  │ │ 验证新密钥│
                    │google_auth│ │change_2fa│ │  pyotp   │
                    └──────────┘ └──────────┘ └──────────┘
```

### 核心流程

```
对每个账号:

1. 创建 BitBrowser 窗口（指纹隔离）
2. 通过 Playwright 连接浏览器
3. 自动登录 Google 账号
   ├─ 输入邮箱/密码
   ├─ 处理 2FA 验证（用旧密钥 + pyotp 生成验证码）
   └─ 处理辅助邮箱验证
4. 导航到 2FA 设置页面
5. 输入当前 2FA 验证码
6. 点击 "Change authenticator app"
7. 点击 "Can't scan it?" → 获取文本密钥
8. 提取新的 2FA 密钥
9. 用新密钥生成验证码 → 点击 "Verify" 完成验证
10. 保存新密钥 → 关闭浏览器 → 删除窗口
```

### 关键技术

| 技术 | 说明 |
|------|------|
| **BitBrowser** | 每个账号使用独立指纹浏览器窗口，避免关联风险 |
| **Playwright** | 通过 CDP WebSocket 连接 BitBrowser 实例，自动化页面操作 |
| **pyotp** | 根据 2FA Base32 密钥实时生成 TOTP 验证码 |
| **Playwright `.or()` 智能等待** | 并行检测多种页面状态，自动处理不同验证场景 |
| **分批 + 并发** | 分批创建/销毁浏览器窗口，配合 `asyncio.Semaphore` 控制并发 |

---

## 💻 环境要求

| 项目 | 要求 |
|------|------|
| **操作系统** | Windows 10/11 或 macOS |
| **Python** | 3.10+ |
| **BitBrowser** | [比特浏览器](https://www.bitbrowser.cn/) — 需安装并运行 |
| **网络** | 需能正常访问 Google 服务 |

---

## 🚀 快速开始

### 1. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

### 2. 安装并启动 BitBrowser

1. 下载安装 [比特浏览器](https://www.bitbrowser.cn/)
2. 启动 BitBrowser，确保 Local API 运行在默认端口 **54345**

### 3. 准备账号文件

编辑 `accounts.txt`，每行一个账号：

```
邮箱----密码----辅助邮箱----旧2FA密钥
```

示例：
```
example@gmail.com----MyPass123----backup@email.com----ABCDEFGHIJKLMNOP
test@gmail.com----P@ssw0rd!----recover@email.com----QRSTUVWXYZ234567
```

### 4. 运行脚本

```bash
python batch_change_2fa.py
```

### 5. 查看结果

| 文件 | 说明 |
|------|------|
| `2fa_results.txt` | 更改结果汇总（成功的新密钥 + 失败原因） |
| `accounts_new_2fa.txt` | 完整账号文件（旧密钥已替换为新密钥） |

---

## ⚙️ 配置参数

在 `batch_change_2fa.py` 头部可修改：

```python
ACCOUNTS_FILE = "accounts.txt"   # 账号文件路径
CONCURRENCY = 1                  # 并发数（默认 1，即逐个处理）
BATCH_SIZE = 10                  # 每批处理数量（默认 10）
RESULTS_FILE = "2fa_results.txt" # 结果输出文件
```

> **如何提高速度？** 修改 `batch_change_2fa.py` 头部的配置即可：
> - `CONCURRENCY = 3` — 同时处理 3 个账号（需要更多内存，建议 16GB+ 设为 3-5）
> - `BATCH_SIZE = 25` — 每批处理 25 个账号

---

## 📁 项目结构

```
├── batch_change_2fa.py                    # 🚀 入口脚本（直接运行）
├── accounts.txt                           # 📝 账号列表（输入）
├── requirements.txt                       # 📦 Python 依赖
├── README.md                              # 📖 文档
├── data/                                  # 📂 运行时数据（自动创建）
│   └── accounts.db                        #   SQLite 数据库（自动生成）
│
└── src/                                   # 核心源码
    ├── bit_api.py                         #   BitBrowser API 封装
    ├── database.py                        #   数据库管理（SQLite）
    └── google/
        └── backend/
            ├── change_2fa_service.py      #   ⭐ 2FA 更改核心逻辑
            └── google_auth.py             #   Google 登录 + 验证处理
```

### 核心文件说明

| 文件 | 职责 |
|------|------|
| `batch_change_2fa.py` | 入口脚本：读取账号文件 → 分批创建浏览器 → 并发执行 → 保存结果 |
| `change_2fa_service.py` | 单账号 2FA 更改：导航设置页 → 验证身份 → 更换密钥 → 确认新密钥 |
| `google_auth.py` | Google 登录：邮箱/密码/2FA/辅助邮箱等多重验证自动处理 |
| `bit_api.py` | BitBrowser Local API 封装：创建/打开/关闭/删除浏览器窗口 |

---

## ❓ 常见问题

### Q: BitBrowser 连接失败？
确保 BitBrowser 已启动，Local API 运行在端口 `54345`（在 BitBrowser 设置页确认）。

### Q: 2FA 验证码总是失败？
- 系统时间必须准确（TOTP 对时间极其敏感，误差 ≤30 秒）
- 确认 2FA 密钥是有效的 Base32 编码（通常 16-32 位大写字母 + 数字）
- 脚本会自动等待验证码刷新（30 秒周期），但如果网络延迟大可能超时

### Q: 卡在某个账号怎么办？
直接终止脚本重新运行即可。脚本会自动跳过已成功的账号（断点续传）。

### Q: 并发数设多少合适？
- 8GB 内存：`CONCURRENCY = 1-2`
- 16GB 内存：`CONCURRENCY = 3-5`
- 过高的并发可能导致 BitBrowser 窗口卡死

### Q: 密码中包含 `----` 怎么办？
目前分隔符固定为 `----`，密码中不能包含该字符串。如需修改，可在 `batch_change_2fa.py` 的 `load_accounts_from_file()` 中更改解析逻辑。

---

## 🙏 鸣谢

- [Leclee/Auto_All_System](https://github.com/Leclee/Auto_All_System) — 原始项目
- [BitBrowser](https://www.bitbrowser.cn/) — 指纹浏览器
- [Playwright](https://playwright.dev/) — 浏览器自动化
- [pyotp](https://github.com/pyauth/pyotp) — TOTP 验证码生成

---

## ⚠️ 免责声明

1. 本项目仅供学习和研究用途，请遵守 Google 服务条款
2. 使用者需自行承担使用本工具的所有风险
3. 不得将本工具用于任何非法目的
4. 作者不对因使用本工具造成的任何损失承担责任
