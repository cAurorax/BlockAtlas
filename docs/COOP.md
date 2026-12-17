# 联机大厅

联机大厅管理本机 Radmin VPN 并分享邀请地址。房主和成员各自从「启动游戏」打开 Minecraft。大厅不会下载独立服务端、创建世界、修改白名单或自动同意许可。

## 连接网络

- 同一 Wi-Fi 或有线局域网内，房主选择「本地局域网」，核对本机 IPv4 地址即可。
- 异地联机时，双方在 Windows 安装 [Radmin VPN](https://www.radmin-vpn.com/)，点击大厅里的「启动虚拟局域网」。在 Radmin 窗口中由一人创建网络，其他人加入该网络。具体步骤见[官方帮助](https://www.radmin-vpn.com/help/)。
- 服务运行和虚拟网卡拥有 IP 都不能证明两人已在同一网络。请在 Radmin 中确认。如果系统拒绝控制服务，可在 Radmin 中使用电源按钮并返回大厅刷新。
- 大厅只读取本机网络状态，不收集虚拟网络的名称或密码。可以在安装游戏前配置网络。

## 我是房主

1. 在 Minecraft 中进入要分享的单人世界，按 Esc，选择「对局域网开放」并确认。
2. 在大厅选好网络，核对 IP，填写游戏聊天栏显示的本次端口。多网卡设备可手动选择或修改 IP。请勿把本机回环地址、工坊网页端口当作邀请地址。
3. 复制完整地址或发到好友和群聊。游戏可能在下次开放世界时改用其他端口。
4. 结束游戏时保存并退出世界。「停止虚拟局域网」会断开本机所有依赖 Radmin 的连接，游戏仍会运行。本地局域网内仍有可能访问这个世界。

## 我是成员

复制房主发来的地址，进入 Minecraft「多人游戏 → 直接连接」，粘贴完整地址并加入。连接失败时先核对网络、房主是否仍在世界内、本次端口、Minecraft 版本和双方需要的 Mod。

## 本机接口

[网络接口](../atlas/coop/server.py)只在本机模式和单机模式注册。登录后从本机访问以下接口。

| 接口 | 功能 |
| --- | --- |
| `GET /api/coop/status` | 查询 Radmin 服务状态、虚拟 IP 以及本地网络的 IPv4 地址 |
| `POST /api/coop/radmin/start` | 使用当前权限启动 Radmin VPN 控制服务，等待状态确认 |
| `POST /api/coop/radmin/stop` | 在[联机页](../frontend/js/coop/coop.js)确认后停止 Radmin VPN 控制服务 |
| `POST /api/coop/radmin/open` | 打开已安装的 Radmin VPN 窗口，供玩家创建或加入网络 |

旧的开服、停服、服务端日志、房间状态、就绪和自动加入接口已移除。原有 `coop-server/` 文件与数据库中的历史记录保留，联机大厅不再读写它们。

## 复测

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/unit/test_coop.py
.\.venv\Scripts\python.exe -B -m tests.verify_all --only coop ui --require-browser
```

自动化测试用模拟的系统服务和网卡覆盖启动、停止确认、权限不足及邀请地址生成。实际跨设备联机需双方使用已连接的 Radmin 或同一局域网进行验证。
