# 固定种子筛选器

扫描脚本在 Git 工程的 `seed-tools/` 中。运行 `node 路径/scan.mjs 8192`，输出到当前目录。使用 Node.js 20 或更高版本，无需 npm 安装、联网、游戏文件或显卡。程序生成 `ranking.json` 与 `best-route.json`。在保存路线 JSON 的目录中执行 `node 路径/verify-route.mjs` 可逐一复核种子哈希、房间、边界门、物品以及坐标。

本次设定为原版 1.3.11、Safe、不看序章。统计从 `start` 房间到 `gateaentrance` 过了多少次房间边界（往返分别计数）。各房间内部的操作、电梯、表层撤离以及敌人反应需要在真实游戏中验证。排名仅针对设定的一组字符串与这条道具收集路线。筛选时避开维护隧道、SCP-860 森林、特斯拉线圈等路段，也排除地图工具报告明显残留重叠的候选。

地图由 [Regalis11/scpcb](https://github.com/Regalis11/scpcb/tree/edb8fe0840b78f14d1aef3a0bf6174630e7be296) 的社区移植 [Syial/scpcb-mapgen](https://github.com/Syial/scpcb-mapgen/tree/e92a7bd458980ea34203b0c9769b19b1040dad8e) 计算。本次实际运行上游六张地图的 7,321 项房间边界浮点比较，全部通过。程序使用真实相邻门图，格子和世界坐标以房间避让交换后的格子位置为准。地图图形对照只能检验地图，不能验证角色操作。

`mapgen.mjs` 由 Syial 的 TypeScript 和地图数据经 esbuild 打包。原游戏作者为 Joonas Rikkonen（Regalis）及项目贡献者，源代码采用 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)；Syial 的移植及由它打包的地图生成器沿用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)，全文在 `LICENSE-mapgen.txt`。新增文件为路线评估与验证脚本。`mapgen-entry.ts` 是可选的重建入口，将指定版本的上游源码放在旁边的 `scpcb-mapgen-main` 目录下，安装上游锁定的依赖后执行 `scpcb-mapgen-main/node_modules/.bin/esbuild mapgen-entry.ts --bundle --platform=node --format=esm --outfile=mapgen.mjs`。
