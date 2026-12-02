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
