# Windows 本机 Codex 接手

请在我的 Windows 电脑接手 `qcya/scp-cb-a1-runner`，使用现有的运行器、录制器和 Steam 单人版。请直接运行、排错并交付可播放的 A1 视频。代码从 GitHub 的 `main` 分支取得。游戏本体由 Steam 提供。[Steam 单人版](https://store.steampowered.com/app/2178380/)

## 先跑一局

1. 从仓库根目录开始，确认有 64 位 Windows 和 Python 3.11 或以上，并检查 Steam 游戏分支为 `v1.3.11-speedrunning`。已有仓库先保留本地改动、同步 `main`。运行下面的 PowerShell 命令。若 Steam 库在非默认路径，检查命令可加 `--game`，录制命令可加 `--steam-dir`，都传实际游戏目录。
2. 让游戏窗口保持前台。使用 Safe、跳过序章、场景种子 173、Perfect RNG，一命从收容室出发。首选 `PC011100000110T`，地图模型预计全程 34 次跨房。依据本局的原生房间图和事件确认 106 陷坑与 008 是否存在，再按路线行动。
3. 先取得面具和一级卡，刷卡拿二级卡，在 914 用 Very Fine 取得并戴上强化防毒面具、拿到 Omni 卡。走原生陷坑，经口袋维度进重收容区。若本局确认没有 008，去电控室关远程门控、去见 079、回电控室恢复门控，走 Gate A 地表隧道。全程让 106 保持未收容，等混沌分裂者对白和原生 A1 结局。
4. 相机平滑，安全时看着道具，用真正的 Windows 光标移动拾取。开关普通门按游戏选中的近身按钮交互，遇到 173 时保持视线。保留游戏原声与原生 HUD，额外显示只要右下角 FPS，左上角留给水印。全程禁用存读档、控制台、无敌、穿墙、写坐标和改结局标志。

```powershell
py -3 runner/__main__.py --check
$take = ".\my-takes\A1-$(Get-Date -Format yyyyMMdd-HHmmss)"
py -3 recording/watch.py --launch --early-106-seed PC011100000110T --out $take
```

## 已验证与待交付

- 原种子 `QC000101010111H` 的同一条生命已经跑通 914、监控室、008，后来也从 106 口袋自然返回重收容区。开门时按钮在角色身后的案例有原生记录。另外一次独立进程重放已比对前 3000 个可操作帧。开发中曾重接输入客户端。[实机证据](runner/observed/)
- `PC011100000110T` 已在 GitHub `legacy-speedrunning` 游戏副本从新局一命走到原生 A1，实跑 11:57.689，独立重放通过，用时 11:45.875。本局的原生房间图确认有 106 陷坑且缺 008，实际完成 914、进出口袋、电控、079 和 Gate A。成绩超过八分钟，先保留此实跑再优化。
- 若实机生成不符，仓库另有候选 `PC110111001110z` 和 `QC011001000111H`。其他卡点先看本次尝试的日志、原生门状态、角色位置和当前目标，修对应动作后从新局验收。每次录制使用新的输出目录。
- 完成条件为同一局达到原生 A1，独立新进程重放通过，`result.json` 中有 `verified_replay=true`，且成片 `A1.mp4` 有可见画面、可听游戏声和结尾对白。报告两次实际用时及成片绝对路径。八分钟按首个可操作时刻至触发 A1 的实际墙钟计；先保留真实通关成片，再优化。将必要的代码修复推回仓库，游戏资源和录像留在本机。

## 后台实跑与原生逐帧渲染

可以用 `--game` 指向 GitHub 的 `legacy-speedrunning` 游戏数据。`--background` 只向这份游戏进程送入键鼠，`--resolution 1920x1080` 设置录制版的原生画面尺寸。先用跑图命令生成 `work/run/attempts` 中的 `reference-candidate.json`。原声用独立 OBS 配置采集 `SCP-A1.exe` 的进程音频。音频文件同名的 `.json` 中，`start_tick` 是录制开始时的 Windows `timeGetTime()` 值。

用子悦汉化组的本地简体包运行 `recording/localize_game.py --game <录制副本> --pack <本地汉化包> --font C:\Windows\Fonts\msyh.ttc`。这会安装兼容的中文贴图、物品名、常用提示与语音索引，需要 Pillow。游戏逻辑沿用跑图构建。

用 Visual Studio 的 x86 开发者命令提示符构建渲染 DLL。如果编译器的包含路径中有 NVIDIA `nvEncodeAPI.h`，渲染会通过同一显卡上的 Direct3D 11 共享纹理编码，否则从 Direct3D 9 后台缓冲区读回。

```powershell
cl /nologo /LD /O2 /EHsc /std:c++17 recording\d3d9_frames.cpp d3d9.lib d3d11.lib dxgi.lib /link /OUT:CBRender.dll
py -3 recording/render_replay.py --draft --game <录制副本> --ffmpeg <ffmpeg.exe> --dll <CBRender.dll> --reference <原始A1尝试目录> --audio <原声文件> --translation <汉化包的Data\subtitles.ini> --out <新审片目录>
```

导出器以每个逻辑帧的原始用时对齐画面和原声，只为游戏实际触发的人声生成字幕。先交付 1080p60 的 `A1-preview.mp4`。确认走法、镜头和字幕后，再用 4K 实跑记录去掉 `--draft` 渲染 `A1.mp4`。验证记录保存在独立重放的尝试目录。
