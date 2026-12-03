# Windows 实跑与验收

## 开始一局

从 [上游固定提交](https://github.com/SCP-CB-CPP/scpcb/tree/ccf7283343c9004a7833910769cc3eefe8190deb) 取得 GitHub 版 v1.3.11 游戏资源。Windows 端保留已有安装，运行器在 `--work` 目录准备独立副本和经过版本校验的构建工具。

```powershell
$game = 'D:\Games\SCP-Containment-Breach-1.3.11'
$work = 'D:\SCP-A1-work'
py -3 runner --check --game $game
py -3 runner --game $game --work $work --background --resolution 1920x1080 --early-106-seed PC011100000110T --difficulty keter --log-jobs 1
```

纯日志实跑仍执行原生输入、碰撞、敌人、物品和结局逻辑，关闭三维输出。日志在 `work/log-runs/<批次>/job-01/attempt`。检查死亡、门、位置和当前阶段后再决定怎样重试。

- `--roll-reference <attempt>` 只接受已有的原版单张 Omni 抽取记录。复用该次开局随机种子，超精加工仅投入二级卡和防毒面具。
- `--log-prefix <attempt>` 可从全新的游戏进程重放完成 914 的输入前缀，再接后半程。采纳成片前仍须在另一个新进程完整重放。
- 本路线先确认 SCP-106 陷坑存在、SCP-008 缺失，再走 914、口袋维度、电控室、079 和 Gate A。过门后及时关门，安全路段面向行进方向，直接威胁下才盯住 173 退行。

## 验收与录制

实机通过时，`reference-candidate.json` 记录原生 A1、一命状态、地图、事件、914 产出和输入带校验。新游戏重放生成 `result.json`，核对逻辑步、玩家与 SCP-173 轨迹、结尾对白、右上角与结算的毫秒时间。成片实际墙钟 5:58.323，背包停表成绩 5:49.137。

[后台录制、汉化和导出](recording/README.md)
