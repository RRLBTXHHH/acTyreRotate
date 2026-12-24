# 更新记录

## [V1.2](https://github.com/RRLBTXHHH/acTyreRotate/releases/tag/v1.2) · 2026-12-24

- 同步 LIUZR（`carl0900`）提供的 v1.2 原包。低滑移时，轮胎外侧的滑移条呈柔白色，滑移增加时逐渐转为亮绿。条高和透明度也随滑移分段变化。
- 设置页新增 `Soft White Max`，默认值为 0.40。`Bright Green Max` 的默认值从 0.60 调至 0.80。黄色和红色阈值仍为 1.10 和 2.50。
- 磨损计算、剩余圈数预测、安装路径和图标沿用 V1.1。

## [V1.1](https://github.com/RRLBTXHHH/acTyreRotate/releases/tag/v1.1) · 2026-12-24

- 主分支改用 LIUZR（`carl0900`）提供的 CSP Lua 版本。保留应用名 `acTyreRotate` 和窗口 ID `main`。
- 统一清单与设置页版本号，补充原开发者署名。原始 Lua 包曾沿用 1.0 编号。与该 Lua 包相比，本次保留遥测计算、绘制和默认参数。
- 安装目录改为 `apps/lua/acTyreRotate/`。Python 与 Lua 的设置独立，升级步骤见[使用指南](docs/USAGE.md)。
- 采用 GPL-3.0-only，提供中英文使用指南、离线测试、安装包构建脚本与 SHA-256 校验值。

## [V1.0](https://github.com/RRLBTXHHH/acTyreRotate/tree/v1.0) · Python

保留原始 Python 文件、默认参数、数字纹理和开关图标。标签 `v1.0` 指向原始导入提交。后续的 [Python 开发文档和测试](https://github.com/RRLBTXHHH/acTyreRotate/tree/235e92a) 也保留在历史中。
