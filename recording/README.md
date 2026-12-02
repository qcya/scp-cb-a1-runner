# 录制游戏窗口

这组独立工具用 Windows Graphics Capture 录制前台游戏的客户区和系统光标，用 WASAPI 采集该游戏进程的声音。适用于 Windows 10 2004 或更新版本、64 位 Windows 和 Python 3.11+。主运行器也可以单独运行。

在仓库根目录打开 PowerShell，运行下方命令。首次启动会下载并校验 wcap 和 FFmpeg，随后自动启动游戏。输出目录须为空，游戏窗口需保持在前台。[wcap 作者项目](https://github.com/mmozeiko/wcap)

```powershell
py -3 recording/watch.py --launch --out ".\my-takes\reference"
```

默认自动查找 Steam。如需指定安装目录，加上 `--steam-dir "D:\SteamLibrary\steamapps\common\游戏目录"`。已有工作副本可用 `--game "工作目录\run\game"` 指定。也可以省略 `--launch`，待录制器就绪后从另一终端启动游戏。每次调用录制一个游戏进程。初次成功后运行器还会进行独立重放验证，后续再次运行同一命令时请更换输出目录。

完整母版为 `full.mkv`。收到同一新局的原生 A1 回执、守卫退场与混沌分裂者对白记录后，程序会用游戏墙钟裁出从收容室首个可玩帧到结局的 `A1.mp4`，并验证画面运动和音轨。`recording.json` 列出输出文件与是否属于已验证的重放。失败或按 Ctrl+C 提前结束时，已采集的素材保存在母版中。若现场采集到的画面未覆盖整个区间，查看 `recording.json` 中的原因。
