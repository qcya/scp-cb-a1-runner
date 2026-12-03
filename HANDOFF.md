# Windows 本机 Codex 接手

在 Windows 上使用 `qcya/scp-cb-a1-runner` 的现有运行器和录制器。游戏资源用 GitHub `legacy-speedrunning` 的 1.3.11 原版副本。[上游游戏项目](https://github.com/SCP-CB-CPP/scpcb)

## 先跑一局

1. 从仓库根目录开始，确认有 64 位 Windows 和 Python 3.11 或以上。已有仓库先保留本地改动、同步 `main`，把 `--game` 指向解包后的原版游戏数据目录。
2. 在后台用原版 Keter、跳过序章、场景种子 173，从收容室开始新的一命。关闭 Perfect RNG。口袋分岔用地图种子与既有场景种子初始化独立的游戏随机流，914 保留原版的随机配方。首选 `PC011100000110T`，以本局的原生房间图和事件确认 106 陷坑和 008 是否存在。
3. 拿面具和两张起始门卡。普通新局可以在 914 用 Very Fine 加工一级卡、二级卡和防毒面具。已实测第一抽出万能卡的局可以作为 `--roll-reference`，新局复用它的开局随机种子，只加工二级卡和防毒面具。趁加工拿急救包并整理背包，从出料口取万能卡和强化面具。经原生陷坑进入口袋，走原版出口到重收容区，先离开 106 的追击范围再用药。依次关远程门控、去见 079、回电控室恢复门控和灯光，再走 Gate A 地表隧道。106 保持未收容，等混沌分裂者对白和原生 A1 结局。
4. 安全路段持续跑，路口用连续曲线接进下一条走廊。物品和普通门由原生手形选择，靠近即可点击。过门顺手关，隔着关门提前眨眼，附近有 173 时保持视线。保留游戏原声、中文广播与人物对白和原生 HUD。画面从开局淡入开始，隐藏加载、种子提示、基础教程和 FPS。地下采用 Gamma 2.0，Gate A 地表采用 Gamma 1.5，左上角留给水印。全程禁用存读档、控制台、无敌、穿墙、写坐标和改结局标志。

```powershell
$game = 'D:\Games\SCP-Containment-Breach-1.3.11'
py -3 runner/__main__.py --check --game $game
py -3 runner/__main__.py --game $game --background --resolution 1920x1080 --early-106-seed PC011100000110T --difficulty keter --log-jobs 6
```

## 已验证与待交付

- 原种子 `QC000101010111H` 的同一条生命已经跑通 914、监控室、008，后来也从 106 口袋自然返回重收容区。开门时按钮在角色身后的案例有原生记录。另外一次独立进程重放已比对前 3000 个可操作帧。开发中曾重接输入客户端。[实机证据](runner/observed/)
- `PC011100000110T` 已在 GitHub `legacy-speedrunning` 游戏副本从新局一命走到原生 A1，实跑 11:57.689，独立重放通过，用时 11:45.875。该历史局启用了 Perfect RNG。本局的原生房间图确认有 106 陷坑且缺 008，实际完成 914、进出口袋、电控、079 和 Gate A。成绩超过八分钟，先保留此实跑再优化。
- 同一地图种子已关闭 Perfect RNG，在后台纯日志实跑中用原版 914 五级卡通关 A1，实测 11:15.492。
- 提速版已在同一地图种子用原版五级卡触发 A1。原生墙钟 8:17.945，背包停表计时 7:58.832。
- 同一种子的原版超精加工局产出一张万能卡、一张万事达卡和一个强化面具，原生 Safe 一命 A1 墙钟 8:49.767。
- 首选种子的 Keter 局以 6:54.602 的墙钟触发原生一命 A1。独立重放逐帧核对 21,957 个玩法帧，重放墙钟 6:23.876，结算与右上角同为 6:06.824。两次均用实机原版抽出的单张万能卡路线。
- 若实机生成不符，仓库另有候选 `PC110111001110z` 和 `QC011001000111H`。其他卡点先看本次尝试的日志、原生门状态、角色位置和当前目标，修对应动作后从新局验收。每次录制使用新的输出目录。
- 完成条件为同一局达到原生 A1，独立新进程重放通过，`result.json` 中有 `verified_replay=true`，且成片 `A1.mp4` 有可见画面、可听游戏声、结尾对白和完整原生结算。结算时间与右上角冻结计时相同。报告两次实际用时及成片绝对路径。八分钟按首个可操作时刻至触发 A1 的实际墙钟计；先保留真实通关成片，再优化。将必要的代码修复推回仓库，游戏资源和录像留在本机。

## 后台日志实跑

```powershell
py -3 runner --game <GitHub 版游戏目录> --work <本机工作目录> --background --early-106-seed PC011100000110T --resolution 1920x1080 --difficulty keter --log-jobs 6
```

每局使用独立进程和目录。游戏继续执行原生输入、碰撞、AI、物品和结局逻辑，游玩时跳过三维绘制和画面输出。日志局的游戏音量设为零，原声从后续独立重放进程采集。日志保存在 `work/log-runs/<批次>/job-XX/attempt`。游戏触发 A1 并通过一命、原生房间、出场和对白检查后，脚本生成 `reference-candidate.json`。其中 `graphics.world_draws=0` 证明该局没有三维绘制。

原版五级卡路线也能通过首选种子的重收容区出口。914 使用原版 Fine 配方，二级升三级，三级升四级，四级升五级。一级卡用于准备一张备用三级卡，在第一次三级升四级失败时做第二次原版抽取。第一轮加工时拿到的急救包可随第二轮 Fine 升为小急救包，供口袋出口安全时使用。Perfect RNG 保持关闭。

当前首选种子走 Very Fine 路线。只保留实机出一张 Omni、一张万事达卡和一个强化面具的局，配方和概率沿用原版。此前已验证的五级卡局留作路线参考。

已在 914 抽到合格产出但后面失败时，可用 `--log-prefix <该局的 attempt 目录>` 从新进程重放那段已录入的开头。游戏从收容室开始，正常执行到 914，再交给控制器。成局的完整输入带仍需从头独立重放，并核对开头的每个逻辑帧。

## 后台实跑与原生逐帧渲染

可以用 `--game` 指向 GitHub 的 `legacy-speedrunning` 游戏数据。`--background` 只向这份游戏进程送入键鼠，`--resolution 1920x1080` 设置录制版的原生画面尺寸。先用跑图命令生成 `reference-candidate.json`，再用相同的游戏构建开独立进程重放。`--obs-control` 指向 SCP 专用便携 OBS 的控制目录，其中有 `obs-state.txt`、`obs-request.txt` 和 `obs-takes`。该实例只采集 `SCP-A1.exe` 的进程音频。音频文件同名的 `.json` 中，`start_tick` 是录制开始时的 Windows `timeGetTime()` 值。

用子悦汉化组的本地简体包运行 `recording/localize_game.py --game <录制副本> --pack <本地汉化包> --font C:\Windows\Fonts\msyh.ttc`。这会安装兼容的中文贴图、物品名、常用提示与语音索引，需要 Pillow。只刷新界面文字时加上 `--ui-only`，沿用本机已有贴图。游戏逻辑沿用跑图构建。

用 Visual Studio 的 x86 开发者命令提示符构建渲染 DLL。如果编译器的包含路径中有 NVIDIA `nvEncodeAPI.h`，渲染会通过同一显卡上的 Direct3D 11 共享纹理编码，否则从 Direct3D 9 后台缓冲区读回。

```powershell
cl /nologo /LD /O2 /EHsc /std:c++17 recording\d3d9_frames.cpp d3d9.lib d3d11.lib dxgi.lib /link /OUT:CBRender.dll
py -3 recording/render_replay.py --draft --game <录制副本> --ffmpeg <ffmpeg.exe> --dll <CBRender.dll> --reference <原始A1尝试目录> --obs-control <SCP专用OBS控制目录> --translation <汉化包的Data\subtitles.ini> --out <新审片目录>
```

导出器以每个逻辑帧的原始用时对齐画面和原声，只为游戏实际触发的人声生成字幕。可用 `--audio-advance-ms` 补偿实测的音频采集延迟。需要在混沌分裂者过场后收尾时，加上 `--end-on-whiteout`，独立重放仍会验完整 A1 结算。先交付 1080p60 的 `A1-preview.mp4`。确认走法、镜头和字幕后，再用 4K 实跑记录去掉 `--draft` 渲染 `A1.mp4`。验证记录保存在独立重放的尝试目录。右上角显示背包暂停计时，结算记录同时保留原生墙钟时间。
