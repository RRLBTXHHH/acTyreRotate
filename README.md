# acTyreRotate V1.1

Assetto Corsa 的四轮轮胎 HUD。用一个透明窗口查看四个车轮的胎压、胎芯温度、滑移和磨损，根据消耗最快的轮胎估算还能跑多少圈。适用于支持 Lua 应用的 Custom Shaders Patch（CSP）。

**[下载 V1.1 安装包](https://github.com/RRLBTXHHH/acTyreRotate/releases/download/v1.1/acTyreRotate_v1.1.zip)** · [中文使用指南](docs/USAGE.md) · [English guide](docs/USAGE_EN.md) · [开发与测试](docs/DEVELOPMENT.md) · [更新记录](CHANGELOG.md)

## 三步上车

1. 退出驾驶会话。用过 Python 版的玩家先在 Content Manager 的 Assetto Corsa 应用设置里禁用旧版 `acTyreRotate`，记下缩放和窗口位置。
2. 把上方的 `acTyreRotate_v1.1.zip` 拖进 Content Manager，打开下载列表并点击安装。手动安装可把包内的 `apps` 合并到含 `acs.exe` 的游戏根目录。
3. 进入练习赛，在右侧应用栏打开 **acTyreRotate**。打开应用设置，看到 `acTyreRotate V1.1 Settings` 就是新版。默认缩放 100%，点中间的 `+` 三次可调到 130%。

如果下载的是 GitHub 的 `Source code` 压缩包，请先解开外层源码目录，只复制 [apps/lua/acTyreRotate](apps/lua/acTyreRotate) 到游戏的 `apps/lua/` 下。安装 Lua 版不会自动移除 Python 版。

## 看懂窗口

| 位置 | 读数 |
| --- | --- |
| 上排 / 下排 | 前轮 / 后轮，左右与驾驶方向一致 |
| 轮胎上方或下方的白字 | 胎压，单位 PSI |
| 胎块内的数字和底色 | 胎芯温度（°C），蓝色偏冷，绿色接近工作区，橙红偏热 |
| 外侧弹性条 / 最外侧细条 | 滑移强度 / 估计剩余寿命 |
| 中央 `Laps` | 四轮有效估计的最小值，关闭磨损时显示 `NO WEAR` |

不同车辆提供的磨损数据不同。起步时出现 `-- Laps` 可以先正常跑一圈。详见[估算方法与常见问题](docs/USAGE.md)。

## 版本与署名

- 原开发者 **LIUZR**，GitHub 用户名 `carl0900`。V1.1 延续其提供的 Lua 实现及图标。
- [RRLBTXHHH](https://github.com/RRLBTXHHH) 负责仓库维护、版本整理、文档、测试与打包。
- [V1.1 Lua 源码](apps/lua/acTyreRotate/acTyreRotate.lua) · [应用清单](apps/lua/acTyreRotate/manifest.ini) · [V1.0 Python 历史快照](https://github.com/RRLBTXHHH/acTyreRotate/tree/v1.0)

本项目按 [GNU General Public License 第 3 版](LICENSE)（`GPL-3.0-only`）发布。经授权，许可范围包括本仓库中的 Lua 版、历史 Python 版及随附的项目素材。项目不附带游戏、CSP 或系统字体。软件按现状提供，不作担保。
