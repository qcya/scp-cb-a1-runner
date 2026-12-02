# 录制游戏窗口

这组独立工具用 Windows Graphics Capture 录制前台游戏的客户区和系统光标，用 WASAPI 采集该游戏进程的声音。适用于 Windows 10 2004 或更新版本、64 位 Windows 和 Python 3.11+。主运行器也可以单独运行。

1. 从 wcap 的作者页面获取 x64 可执行文件，放在此目录的 `capture/wcap-x64.exe`。录制器校验的 SHA-256 为 `4bd124febf537f0f569bd5cb7486ddbb9e664b509f39e421e6949767829b6be6`。[wcap 项目](https://github.com/mmozeiko/wcap) · [作者提供的 x64 下载](https://raw.githubusercontent.com/wiki/mmozeiko/wcap/wcap-x64.exe)
2. 在第一个终端执行以下命令。输出目录须为空，默认等待十五分钟。使用自定义工作目录时，加上 `--game "工作目录\run\game"`。
3. 在第二个终端启动主运行器，然后保持游戏前台。录制器只附加到该工作副本的 `SCP-A1.exe`。第一个游戏进程退出时封装母版。每次调用记录一个进程，重放局需单独录制。

```powershell
py -3.11 recording/watch.py --out ".\my-takes\reference"
```

`recording.json` 记录采集状态，成功的母版为 `full.mkv`。提前停止时在录制器的终端按 Ctrl+C。若初始化或封装失败，可查看该目录的状态和已经写出的素材。程序会按固定 SHA-256 获取其兼容的 FFmpeg 构建；也支持将散列匹配的 `ffmpeg.exe` 放在 `recording/capture/`。可使用 `record_media.py` 分析画面、音轨并按时间范围导出。通关和重放验证结果由主运行器写到本次运行的 `result.json`。录制器的母版可以包含失败或中途停止的素材。
