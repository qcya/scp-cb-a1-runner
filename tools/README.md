# 构建可移植源码

`python tools/build_portable.py` 从 `runner/` 收集源码、测试及测试数据，在 `dist/` 生成两个入口。使用 `--output 目录` 可指定目的地。单文件版把每个模块的文本明文嵌入字典；zipapp 可直接交给 Python，也可用 ZIP 工具查看。构建时固定条目顺序、时间戳和权限。相同源文件使用同一 Python 与 zlib 版本，可以得到相同的输出散列。

`portable_header.txt` 和 `portable_footer.txt` 是单文件的提取及启动模板。维护游戏逻辑时改 `runner/`，维护发行格式时改本目录。可选的种子扫描和桌面录制工具随 Git 工程单独提供。
