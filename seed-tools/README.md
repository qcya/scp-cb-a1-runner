# 路线搜索和复核

需要 Node.js 20+。本目录含可直接调用的地图生成器和两种扫描程序。计算以 1.3.11、Safe、跳过序章为基础，枚举种子并按过门次数排序。筛选会避开若干不适合当前控制器的事件与房间。当前 Steam 脚本还会根据实机路点核对并重建它的路线。

从仓库根目录验证随附结果：

```powershell
cd runner/seeds
node ../../seed-tools/verify-route.mjs
node ../../seed-tools/verify-route.mjs --sprint
node ../../seed-tools/compare-live.mjs ../observed/Steam-branch-CB-map.tsv sprint-route.json
```

重新搜索会在当前目录写入排行和路线文件。使用单独的工作目录可保留随附的参考路线：

```powershell
mkdir scan-output
cd scan-output
node ../seed-tools/scan.mjs 8192
node ../seed-tools/scan-sprint.mjs 0 65536 sprint-ranking.json
```

`scan.mjs` 搜索 Fine 加工、049、较高门卡的可靠路线。短路线使用 Very Fine 和游戏内置 Perfect RNG。扫描输出的过门数没有包括房间内部、电梯、事件等待和地表隧道。生成器来源、改动及可选重建入口见 [上游说明](../runner/seeds/SOURCES.md)。

## 提前走 106 并筛选天然缺少 008 的种子

```powershell
node seed-tools/scan-early-106.mjs 0 1048576 early-106-ranking.json
node seed-tools/test-early-106.mjs
```

共枚举 1,048,576 个文本种子。生成器预测 6,285 张地图没有 008，其中 221 张通过后续条件。程序先查原版命名房的安置，再对候选执行完整生成与重叠检查。出生须朝向当前受测开场，前三段避开已生成的 106 陷坑。路线避开 966、重收容区 `testroom`、维护隧道、林地等房间。排名计入每段房间穿越、部分室内和事件的估计开销，并额外计算一次抵达 914 的代价。特斯拉每次穿越增加 7 分。固定剧情、加工和跑完全程的墙钟时间由实机测量。

首选 `PC011100000110T` 的八段跨房数依次为 6、2、2、5、7、4、4、4。该路线没有特斯拉穿越。生成器按原版房间创建顺序查找第一条 `tunnel`，坐标取自防重叠调整后的网格。入选地图并未通过原生完整游戏验证。扫描结果见 [候选排行](no008-ranking.json)。

### 首选种子的取卡顺序

首段从东向西经过测试室的公共走廊，到储物室取普通面具和一级卡。首选种子的测试室中心为 `(48,128)`，主走廊与东西相邻房连通。原版网格 `room2testroom2_opt.rmesh` 的四个高度切面显示，从这一端走到另一端，走廊中轴到墙边的最小距离约 0.375 个游戏单位。原始玩家碰撞体的水平半径是 0.15。一级门禁设在通往二级卡的侧间；储物室的面具与一级卡固定生成。拿到一级卡后，角色回走两次跨房，刷一级门取二级卡，再经两次跨房到 914 刷二级门。

这些位置和房内物件支持 6＋2＋2 的开场估算。34 只计跨房，进入侧间、回头拾物、刷卡及等 914 加工都要额外耗时。依据为固定 Steam 源码 `MapSystem.bb` 第 2495、2506、3586、3600 和 4113 行，以及 `Main.bb` 第 8523 行。[原版门禁与物品](https://github.com/SCP-CB-CPP/scpcb/blob/ccf7283343c9004a7833910769cc3eefe8190deb/MapSystem.bb#L2495) · [玩家碰撞体](https://github.com/SCP-CB-CPP/scpcb/blob/ccf7283343c9004a7833910769cc3eefe8190deb/Main.bb#L8523)
