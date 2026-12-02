# SCP – Containment Breach 一命 A1 自动跑图

用 Windows 键鼠控制真实游戏角色，在固定种子 `QC000101010111H` 上尝试 Gate A 的 A1 结局。程序使用 Steam 单人版的 `v1.3.11-speedrunning` 分支，选择 Safe、跳过序章并启用游戏内置 Perfect RNG。地图、场景随机判定和逻辑步固定，方便复拍同一条路线。

**这条路线已在同一条生命内通过前五个阶段。** 角色带着二级卡撤出测试室，取走 914 加工出的两张 Omni 卡和强化防毒面具，随后在监控室二楼扳下轻收容区封锁开关，并穿上防化服合上了 SCP-008 的容器盖。这次开发实跑从全新游戏开始，全程无存读档。修复门和楼梯的走法时，键鼠控制器曾在同一游戏进程中重新接入。定稿从头直跑到 A1、八分钟内通关和完整重放一致性仍待验证。[914 实测摘录](runner/observed/steam-914-partial.json) · [监控室实测摘录](runner/observed/steam-surveillance-partial.json) · [008 实测摘录](runner/observed/steam-008-partial.json)

## 在 Windows 启动并录制

安装免费 Steam 单人版，在游戏属性的「游戏版本与测试版」中选 `v1.3.11-speedrunning`。录制需要 64 位 Windows 10 2004 或更新版本，以及 Python 3.11 或更新版本。在仓库根目录打开 PowerShell，运行下面这一条命令并让游戏窗口保持在前台。[Steam 下载](https://store.steampowered.com/app/2178380/)

```powershell
py -3 recording/watch.py --launch --out ".\my-takes\reference"
```

这条命令会准备录制组件、启动新局并采集游戏画面和声音。拾取物品时显示 Windows 系统光标，右下角显示 FPS，左上角留给视频水印。`full.mkv` 保留完整采集。只有本局确实到达 A1 且音画校验通过，才会生成 `A1.mp4`。再次录制时请给 `--out` 换个新目录。[录制说明](recording/README.md)

## 单独运行或检查游戏

1. 安装 Python 3.10 或更高版本，以及下方的免费 Steam 单人版。打开 Steam 游戏属性，在「游戏版本与测试版」中选择 `v1.3.11-speedrunning`。[Steam 官方下载及商店页](https://store.steampowered.com/app/2178380/)
2. 在本仓库根目录打开 PowerShell，先检查本机 Steam 资源。检查通过后运行第二条命令，并保持游戏窗口在前台。

```powershell
py -3 runner/__main__.py --check
py -3 runner/__main__.py
```

Steam 库位于其他位置时，可用 `--game "D:\SteamLibrary\steamapps\common\游戏目录"` 指定已有的游戏目录。首次启动从固定提交取得并逐文件校验编译源码与编译器，在 `%LOCALAPPDATA%\SCP-A1-Source` 下建立独立的游戏副本。之后可用 `py -3 runner/__main__.py --last` 查看最近一局的阶段、结果或停止原因。首次自动跑图可按 F12 停止。

## 提前进入 106 的实验路线

```powershell
py -3 runner/__main__.py --early-106
```

默认路线在监控室解除轻收容区封锁。使用这个选项时，角色带着 914 的装备前往本局游戏标出的 106 陷坑，走到房间中心下沉，经口袋维度的走廊抵达重收容区。脚本须实际观察到下沉、进入口袋、从指定隧道出来，以及轻收容区封锁由 1 变为 0，随后沿本局路点去封闭 008。缺少任一条件会报告原因。实验路线单独保存参考带。

目前已有同一生命自然从口袋回到隧道的实录。那局进入口袋时已完成监控室和 008。提前入坑的完整 A1 和耗时仍待新局验证。

## 如何判定通关

拍摄时，角色靠近道具，镜头轻轻转向游戏已选中的物品，随后用真实 Windows 光标点击拾取。普通门按范围交互。游戏认出附近的门钮后，角色直接按下并松开鼠标左键，遇到 173 时继续看着它。一处实测中，松开左键前后镜头只转了约 0.003°，门从 0° 打开至 180°。[普通门实机记录](runner/observed/steam-door-range.json)

脚本从新局出发，拾取防毒面具与一、二级卡，在 914 通过 Very Fine 加工获取强化面具和 Omni 卡，经过监控室、008 和 079，前往 Gate A。路线规划包括 **9 个阶段、59 次跨房间移动**。最后一段从地表进入隧道，由游戏触发混沌分裂者的 A1 剧情。

参考局需要在一条生命内到达原生 A1。脚本随后启动第二个新游戏进程逐步重放，核对结局、死亡或存读档状态、逻辑步、人物与 173 的轨迹、随机和音频查询记录、结尾对白。通过之后才生成可供后续复拍的参考记录。`under_8_min` 单独反映实际墙钟用时。

| 已验证的内容 | 证据 |
| --- | --- |
| 固定种子地图与规划 | Steam 实机导出 104 个房间、780 个路点，短路线涉及的 41 个不同房间与生成器坐标相符，59 次跨房间移动都有连接。 |
| 开场生还和物品 | 角色在上层平台等守卫撤离、出口完全关闭后下楼，取得防毒面具和一级卡。严格模式实跑随后在测试室取得二级卡。 |
| 测试室撤离 | 早先两局在撤离时死亡。调整退出时对 SCP-173 的视线后，另一局在观测 4263 拿到二级卡，观测 4465 带卡回到外面的 `room4info`。 |
| SCP-914 | 同一局进入 914，二级门禁完全打开。普通面具、一级卡和二级卡都在输入舱的有效范围内。Very Fine 加工结束后，观测 7041 记录到输出舱内的两张 Omni 卡和一只强化防毒面具。随后背包中三件物品齐全，游戏确认强化面具已佩戴。 |
| 监控室 | 两道三级门刷开后，角色登上二楼。观测 9897 记录到开关角度 −11.96432°、游戏封锁状态由 1 变为 0，控制器在同一帧确认第四阶段完成。随后原生帧 15278 记录到角色避过 SCP-049、从二楼下楼并回到 `room4info`。 |
| SCP-008 | 第一检查点的两道三级门开启后，角色取得防化服。观测 21855 记录到收容事件变为 2，21859 记录到观察室解锁。第 22227 帧确认第五阶段完成，随后原生遥测显示角色已换回强化防毒面具。 |
| SCP-106 口袋出口 | 同一局在第 26250 个可操作逻辑帧被 106 带入口袋，走出中央通道后，第 26842 帧出现在重收容区的隧道，Omni 卡和强化面具仍在。该局随后抵达重收容区四岔路。最后一次读到角色仍活着，之后虚拟机进程被系统终止，退出码为 137，未取得 A1 回执。[进出口原生帧](runner/observed/steam-pocket-exit.json) · [终止时保留的记录](runner/observed/steam-development-stop.json) |
| 独立进程重放 | 另一对全新游戏进程逐帧重放开场，逻辑帧 1–3000 的全部 15 个可比原生字段一致。两局均在第 2748 帧进入 `room4info`。参考局后来死亡，本次重放验证仅覆盖这 3000 帧。[双边 SHA-256 和字段](runner/observed/steam-replay-first-3000.json) |
| 实际用时 | 在本次虚拟机实跑中，从首个可操作时刻到离开测试室用时 22 分 35.656 秒，到达 914 用时 27 分 12.950 秒。原生 A1 结局回执仍待取得。 |
| 本仓离线检测 | Python 回归测试覆盖输入、寻路、914 操作、173 开场、一命限制、证据判定与重放补丁，另有两套 Node 路线复核。 |

## 修改与构建

| 目录 | 用途 |
| --- | --- |
| [runner](runner/) | 可编辑运行器、Windows 输入、游戏状态读取、Blitz 改编补丁、验收逻辑和测试。 |
| [runner/observed](runner/observed/) | 用于回归测试的去标识地图、开场、测试室撤离、914 加工与失败样本。 |
| [seed-tools](seed-tools/) | 搜索种子并逐项核对每条路线。需要 Node.js 20+。 |
| [recording](recording/) | 可选 Windows 客户区、原生光标及游戏音频录制辅助工具。 |
| [tools](tools/) | 从同一套模块生成可分发的纯文本 Python 单文件和 Python zipapp。 |

```powershell
py -3 runner/__main__.py --self-test
py -3 tools/build_portable.py
py -3 dist/SCP_A1.py --check
py -3 dist/SCP-A1-Source.pyz --self-test
```

两个构建产物都可以用 `--export 空目录` 导出可编辑源文件。开发时直接修改 `runner/` 中的文件，再构建和测试。单独运行游戏只需要 Python 标准库。录制器会在首次启动时下载并校验所需组件。[运行说明](runner/README.md)

## 上游与许可

原作由 Joonas Rikkonen（Regalis）和 SCP 社区贡献者制作。本工程包含自动化、编译改编和地图工具。游戏资源由使用者从 Steam 安装。[原作仓库](https://github.com/Regalis11/scpcb) · [本项目固定的游戏分支提交](https://github.com/SCP-CB-CPP/scpcb/tree/ccf7283343c9004a7833910769cc3eefe8190deb) · [BlitzPRO Legacy 编译器](https://github.com/Euclid-Labs-Studio/BlitzPRO/releases/tag/legacy-v2.100) · [分项许可证与署名](NOTICE.md)
