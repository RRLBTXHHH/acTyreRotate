# 开发与验证

[项目首页](../README.md) · [使用指南](USAGE.md) · [更新记录](../CHANGELOG.md)

## 仓库结构

| 路径 | 职责 |
| --- | --- |
| [acTyreRotate.lua](../apps/lua/acTyreRotate/acTyreRotate.lua) | CSP 入口、参数、车辆曲线处理、遥测计算与绘制 |
| [manifest.ini](../apps/lua/acTyreRotate/manifest.ini) | 应用名、作者、版本、图标和窗口回调 |
| [icon.png](../apps/lua/acTyreRotate/icon.png) | 应用图标 |
| [tests](../tests/) | Lua 模拟环境、行为断言及安装包检查 |
| [build.py](../tools/build.py) | 只打包选定文件，生成 ZIP 与 SHA-256 清单 |

## 代码路径

1. `script.update(dt)` 在首次可用时读取本车 `tyres.ini` 和可用曲线，按轮胎短名缓存前后轴参数。没有匹配项时使用默认数据，包括参考胎压 26.5 PSI 和温区 78–96 °C。
2. `updatePhysics` 按车轮索引 0–3 处理 `ndSlip` 和载荷。颜色取平滑值，条长使用弹簧阻尼模型。每帧时间截断至 0.15 秒，积分子步最长约 8 毫秒。
3. `resetStint` 记录各轮起始磨损、虚拟里程和赛道位置。有效进度仅累计维修区外、跨线修正后大于 0 且小于 0.25 圈的增量。磨损曲线估计和实测速率按距离混合，取四轮有效估计的最小值。
4. `script.windowMain` 在 176 × 238 的基准尺寸上按比例绘制。`script.windowSettings` 通过 `ac.storage` 更新参数。保持清单回调名、目录名和 Lua 文件名一致。

## 离线验证

在仓库根目录执行。建议使用 Python 3.12 和包含 `lupa.luajit21` 的 Lupa 2.9。Python 只用于开发。以下为 Windows PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install lupa==2.9
.\.venv\Scripts\python.exe -B tests/smoke.py
```

[模拟环境](../tests/mock_csp.lua) 提供车辆、场次、输入和绘图接口。[行为测试](../tests/hud.lua) 运行真实应用脚本，检查四轮读数、抬轮、禁用磨损、无曲线估算、爆胎、换胎、缩放边界及重置。打包测试检查文件列表、版本、源码一致性、许可全文、校验值和重复构建。

[磨损曲线测试](../tests/wear_curve.lua) 使用一条合成曲线，验证理论圈数、磨损倍率、跨越起终点、实测速率接管及换胎后的结果。

模拟测试无法验证真实 CSP 接口、车辆曲线差异、字体渲染、CM 识别和联机兼容性。进入游戏后建议按以下步骤复核。

- 用一辆原版车开启磨损，检查四轮对应关系和胎压。跑两圈后观察预测，进站换胎检查重新采样。
- 关闭磨损，检查 `NO WEAR`。用另一辆车测试数据缺失时的显示。
- 调至 1.3x、移动窗口、切换 HUD 桌面并重进会话，检查位置和设置。测试重置与白色提示开关。
- 分别检查单机重开、联机场次切换和 CSP Lua 日志。

## 构建安装包

```powershell
python -B tools/build.py
Get-FileHash .\dist\acTyreRotate_v1.2.zip -Algorithm SHA256
Get-Content .\dist\SHA256SUMS.txt
```

构建仅依赖 Python 标准库。版本号从 `manifest.ini` 读取，并与设置页交叉核对。ZIP 根目录为 `apps/`，应用目录中只有 Lua、清单、图标、许可全文与两份指南。构建使用固定时间戳及文件顺序，保持输入字节相同时输出一致。`dist/` 不提交到 Git。

## 历史与贡献

```powershell
git log --oneline --decorate
git ls-tree -r --name-only v1.0
git archive --format=zip --output=acTyreRotate_python_v1.0.zip v1.0
```

最后一条仅用于导出 Python 旧版，导出后请把 ZIP 移出仓库。历史快照保留了当时的文件布局，当前授权说明见[项目首页](../README.md)和[许可证](../LICENSE)。

提交改动前运行离线检查，在拉取请求中说明复现方式、CSP 版本和实车验证范围。勿提交个人设置、完整日志、游戏文件或未获授权的素材。版本更新时同步清单、Lua 标题、测试、下载链接和更新记录。发布标签应对应实际打包的提交，并附安装 ZIP 和校验清单。
