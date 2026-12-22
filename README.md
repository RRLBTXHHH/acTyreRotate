# acTyreRotate

Assetto Corsa 的 Python 轮胎 HUD，显示四轮状态、胎压和滑移变化。当前项目从 `acTyreRotate_v1.0.zip` 导入。本地标签 `v1.0` 对应压缩包内的原始文件。

## 项目入口

- [主程序](apps/python/acTyreRotate/acTyreRotate.py) 包含游戏回调、轮胎状态计算及 HUD 绘制。
- [默认参数](apps/python/acTyreRotate/settings_defaults.ini) 控制缩放、背景透明度、滑移阈值和备用目标胎压。运行时生成的 `settings.ini` 只保存个人设置。
- [数字纹理](apps/python/acTyreRotate/g/) 和 [开关图标](content/gui/icons/) 需要保留相对位置。

## 离线验证

在仓库根目录执行 `python -B tests/smoke.py`。测试使用模拟的游戏接口，在临时目录检查初始化、图像加载、渲染调用、缩放和设置保存。真实画面和车辆数据需要在游戏内验证。

## 打包

从仓库根目录执行以下命令，生成只包含已提交的游戏文件的 ZIP。根目录直接保留 `apps` 和 `content` 两个文件夹。

```powershell
New-Item -ItemType Directory -Force -Path dist | Out-Null
git archive --format=zip --output=dist/acTyreRotate.zip HEAD -- apps content
```

原始 ZIP 的 SHA-256 为 `24f818b06b9f7a9601b86030d694dc206b236853a07d1a3f151ff785116730a2`。
