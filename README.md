# GPT 一命通关《SCP：收容失效》A1

这是一次 GPT 自主跑图实验。GPT 在 Windows 上获取、构建并运行《SCP：收容失效》v1.3.11 的 GitHub 速通分支，自己规划路线、操控角色、读日志、修脚本，再从新局重试。成片的键鼠输入全部由 GPT 编写的控制器发出。创作者确定玩法与交付要求，并根据实机审片提出修改意见。

| 成片 | 实测 |
| --- | --- |
| 地图 | `PC011100000110T` |
| 难度与结局 | Keter，一命，Gate A 的原生 A1 |
| 游戏计时 | **5:49.137**，与原生结算一致，背包打开时停表 |
| 实际用时 | **5:58.323**，从开局到触发 A1 |
| 实机重放 | 独立新进程通过，20,801 个可操作逻辑帧一致 |

## 这局怎么跑

跳过序章，从收容室出发。到 SCP-914 用 Very Fine 加工二级卡和防毒面具，取一张 Omni 和一个强化面具。本局地图实测有 SCP-106 陷坑且缺 SCP-008。角色经陷坑进入口袋维度一次，从重收容区出来，经电控室和 SCP-079 恢复远程门禁，保持 106 未收容，最终在 Gate A 等游戏触发混沌分裂者的 A1 结局。

这是固定种子的工具辅助实跑。游戏构建加了输入记录、遥测和重放所需的确定性处理，地图与口袋路线可复现。Perfect RNG 关闭，914 保留原版加工规则，成片复用了曾实机抽到一张 Omni 的开局随机种子。全局使用游戏键鼠操作，无存读档、控制台、无敌、穿墙或写玩家坐标。

## 在 Windows 上运行

需要 64 位 Windows 和 Python 3.11 或更新版本。准备 GitHub 版 `legacy-speedrunning` v1.3.11 游戏目录，在仓库根目录执行：

```powershell
$game = 'D:\Games\SCP-Containment-Breach-1.3.11'
$work = 'D:\SCP-A1-work'
py -3 runner --check --game $game
py -3 runner --game $game --work $work --background --resolution 1920x1080 --early-106-seed PC011100000110T --difficulty keter --log-jobs 1
```

[接手与验收](HANDOFF.md) · [AI 项目说明](AGENTS.md) · [录制与汉化](recording/README.md) · [上游与许可证](NOTICE.md)

本仓保存自动跑图、重放、录制与测试源码。游戏本体、汉化资源包、输入带和视频放在本地工作目录。
