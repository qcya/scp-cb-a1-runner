# 原生画面与游戏原声

先用 [运行器](../HANDOFF.md) 生成合格的 `reference-candidate.json` 与输入带。原生逐帧录制会启动独立进程重放，直接取游戏帧缓冲区。专用 OBS 便携实例只采游戏进程声，控制目录包含 `obs-state.txt`、请求文件和 `obs-takes/`。

使用 Visual Studio x86 开发者命令提示符构建渲染 DLL。加入 NVIDIA SDK 的 `nvEncodeAPI.h` 可启用 GPU 编码。

```powershell
cl /nologo /LD /O2 /EHsc /std:c++17 recording\d3d9_frames.cpp d3d9.lib d3d11.lib dxgi.lib /link /OUT:CBRender.dll
py -3 recording/render_replay.py --draft --end-on-whiteout --game <工作副本> --ffmpeg <ffmpeg.exe> --dll <CBRender.dll> --reference <原始A1尝试目录> --obs-control <SCP专用OBS控制目录> --out <新输出目录>
```

`--draft` 生成 1080p60 的 `A1-preview.mp4`。`--end-on-whiteout` 将视频截在原生白屏处，独立重放仍验证完整 A1 结算。成片从开局淡入开始，保留背包停表的右上角计时，并用字幕标明广播和说话者。音画校验见输出目录的 `recording.json`，一命重放校验见相应尝试目录的 `result.json`。如实测到固定的音频采集延迟，用 `--audio-advance-ms` 补偿。

用子悦汉化组的本地简体包安装中文字幕及界面，需要 Pillow。汉化资源自行取得。

```powershell
py -3 recording/localize_game.py --game <工作副本> --pack <本地简体包> --font C:\Windows\Fonts\msyh.ttc
```

`watch.py` 另提供可选的前台窗口采集流程，使用 Windows Graphics Capture 与 WASAPI。用 `py -3 recording/watch.py --help` 查看参数。
