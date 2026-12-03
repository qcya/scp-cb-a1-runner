# Windows 运行器

公开成片使用 GitHub 版 v1.3.11 速通分支，种子 `PC011100000110T`，Keter 和后台输入。启动命令、地图与一命验收见 [接手文档](../HANDOFF.md)。

`__main__.py` 负责准备独立的游戏构建与目录。`controller.py` 根据原生观测发出键鼠，`navigation.py` 和 `live_plan.py` 用本局房间与路点安排走位。`runner_core.py` 检查游戏回执和独立重放。备用路线及可复现输入保存在 `seeds/`，早期实机样本保存在 `observed/`。

```powershell
py -3 runner --help
py -3 runner --last
py -3 runner --self-test
python -m unittest discover -s runner -p 'test_*.py'
```

[构建可独立分发的运行器](../tools/README.md) · [录制与汉化](../recording/README.md)
