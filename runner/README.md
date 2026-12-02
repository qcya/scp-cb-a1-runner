# SCP 一命 A1 固定路线

每一把都从全新收容室开始。固定地图 `QC000101010111H`、拍摄种子 `173`、Safe 难度，关闭开场并启用 Steam 速通分支内置的 Perfect RNG。路线在 914 使用 Very Fine 获取强化防毒面具和 Omni 卡，完成 008、079 和 A 门流程，让未被收容的 SCP-106 出现在地面，最后进入混沌分裂者的隧道。源代码能否在本机实际跑完全程，以两次新局的游戏记录为准。

## Windows 入口

需要 Python 3.10 或更高版本。在 Steam 安装免费单人版 SCP – Containment Breach（App 2178380），在游戏属性的版本或测试分支列表选择 `v1.3.11-speedrunning`。

```powershell
py -3 SCP_A1.py --check
py -3 SCP_A1.py
```

首次运行从固定提交获取约 1.6 MB 的源码及接口声明、约 9.2 MB 的开发者编译工具，逐文件校验。脚本从本机 Steam 安装中复制资源到自己的工作目录，编译并运行带观测点的游戏。窗口保持前台。按 F12 可以中止首次跑图。启动器使用分支自带的 `enable steam=0` 设置。

## 交给本机 Codex

```powershell
py -3 SCP_A1.py --export SCP-A1-src
cd SCP-A1-src
py -3 __main__.py --self-test
py -3 __main__.py --check
py -3 __main__.py
py -3 __main__.py --last
```

`--last` 打印最近一次的结果或最后三个位置和失败阶段。`--game "D:\SteamLibrary\steamapps\common\游戏目录"` 可以显式指定游戏路径。`controller.py` 处理房间、拾取、914 和机关，`navigation.py` 与 `live_plan.py` 读取本局实际生成的路径。`win_input.py` 在参考局用 Windows 键鼠实现动作，`steam_build.py` 将本项目编入固定版本源码。

## 只有连续两局一致才验收

首次成功的参考局必须在一条生命内获得 914 强化面具和 Omni 卡，并由游戏在 Gate A 地表正式选择 A1。保存、普通加载和快速加载入口被封住，死亡或尝试存读档使该局失效。

游戏逻辑使用固定步长。每个随机调用点按拍摄种子、逻辑步和该调用点本步的调用次数生成数值。参考局还留下游戏实际收到的输入、随机结果和音频状态查询顺序，以及人物、173 和场景状态轨迹。脚本自动启动第二个全新进程，用同一张地图逐步重放。游戏从头计算移动、碰撞、拾取和结局。只有两个新局的生命约束、原生 A1 记录、逻辑步数、查询顺序及逐帧轨迹都通过检查才会写入 `result.json`。只有这种已通过的参考记录会供后续开局使用。遇到分歧，保留实际出错位置。

## 实机进度与计时

早期两局在撤离测试室时死亡。增加退过门框时保持 SCP-173 在视野内的处理后，另一局从全新开场出发，在观测 4263 拿到二级卡，观测 4465 带着面具与两张卡回到 `room4info`。同一局刷开 914 的二级门禁，向输入舱投放这三件物品，将旋钮转到 Very Fine 并启动机器。观测 7041 确认机器复位，输出舱地面同时生成两张 Omni 卡和一只强化防毒面具。随后游戏背包记录到两张 Omni 卡和强化防毒面具，佩戴状态为 2。样本保留了输入和输出两端的物品坐标、门和旋钮角度及原生事件值。全程未存读档。完整 A1 与第二次完整重放仍待验证。[同局实测摘录](observed/steam-914-partial.json)

每次可操作的游戏逻辑更新推进 1/60 游戏秒，观测序号用于在日志中定位场景。真实跑图用时从起始房间首个可操作时刻开始，以游戏写出 A1 结局时的 Windows 毫秒钟读数结束。验收使用两者之差，并严格以小于 480,000 毫秒判断 `under_8_min`。这次虚拟机实跑回到测试室外用时 22 分 35.656 秒，首次到达 914 用时 27 分 12.950 秒。实机重复性要在同一机器、同一编译版本和同一份资源上实际比较。

## 开场 173

脚本会在上层拐角实际触发剧情后等待出口的门完全关闭，然后再下楼。`CB-intro173.tsv` 记录下面的守卫退场时玩家与 173 的距离、高度差，以及原生事件选择接触或移走 173。其他路段按当前视线和眨眼条在安全时机提前按空格。

每局结果在 `%LOCALAPPDATA%\SCP-A1-Source\run\attempts`。`CB-race.tsv` 由游戏原生 A1 分支写入，`CB-173-take.tsv` 记录每个可操作逻辑帧的人物与 173，`CB-tape-status.tsv` 记录第一个不同的调用点，`input.jsonl` 记录参考局路径与背包。`--compare-173 第一次\CB-173-take.tsv 第二次\CB-173-take.tsv` 可单独比较两局的已观测区间。 加上 `--first-ticks 2000` 后，只检查各自从第一个可玩帧算起的前 2,000 帧。这个检查会报告最早出现差异的字段，可提前定位 173、眨眼或输入重放的分歧。随附 `observed/Steam-branch-CB-map.tsv` 是这张地图在 Steam 速通分支实际生成的房间和路点，可检查 9 个路线阶段和 59 次跨房间移动。其余旧版地图和未完成记录只用于回归测试。

## 上游

- Steam 单人版 https://store.steampowered.com/app/2178380/
- 固定使用的速通分支 https://github.com/SCP-CB-CPP/scpcb/tree/ccf7283343c9004a7833910769cc3eefe8190deb
- 开发者指定编译器 https://github.com/Euclid-Labs-Studio/BlitzPRO/releases/tag/legacy-v2.100
- 原作源码 https://github.com/Regalis11/scpcb
- 路线生成来源见 `seeds/SOURCES.md`。游戏改编适用 CC BY-SA 3.0，见 `licenses`。
