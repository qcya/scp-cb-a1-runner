"""Capture one foreground Windows SCP-A1.exe from a runner-owned game directory."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from recording import Desktop, Recorder, winfunc


class GameProcess:
    """Hold a read-only process handle so PID reuse cannot switch the target."""

    def __init__(self, pid, handle, wait, close):
        self.pid = pid
        self.handle = handle
        self.wait = wait
        self.close_handle = close

    def poll(self):
        status = self.wait(self.handle, 0)
        if status == 258:  # WAIT_TIMEOUT
            return None
        if status == 0:  # WAIT_OBJECT_0
            return 0
        raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        self.close_handle(self.handle)


def wait_for_game(binary, timeout):
    desktop = Desktop()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_process = winfunc(kernel, "OpenProcess", wintypes.HANDLE, wintypes.DWORD,
                           wintypes.BOOL, wintypes.DWORD)
    image_name = winfunc(kernel, "QueryFullProcessImageNameW", wintypes.BOOL,
                         wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                         ctypes.POINTER(wintypes.DWORD))
    close = winfunc(kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    wait = winfunc(kernel, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hwnd = desktop.u.GetForegroundWindow()
        if hwnd:
            pid, _ = desktop.owner(hwnd)
            handle = open_process(0x00100000 | 0x1000, False, pid)
            if handle:
                buffer = ctypes.create_unicode_buffer(32768)
                size = wintypes.DWORD(len(buffer))
                if image_name(handle, 0, buffer, ctypes.byref(size)) and Path(buffer.value).resolve() == binary:
                    return GameProcess(pid, handle, wait, close)
                close(handle)
        time.sleep(0.2)
    raise TimeoutError("未等到指定工作目录下的游戏成为前台窗口")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, help="运行器工作副本中的 game 目录")
    parser.add_argument("--out", required=True, type=Path, help="本次录制的空输出目录")
    parser.add_argument("--timeout", type=int, default=900, help="等待游戏窗口的秒数")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    args = parser.parse_args()
    if os.name != "nt" or sys.version_info < (3, 11):
        parser.error("录制辅助工具需要 Windows 和 Python 3.11 或更高版本")
    if min(args.timeout, args.width, args.height) <= 0:
        parser.error("时间和画面尺寸须为正数")
    game = args.game or Path(os.environ["LOCALAPPDATA"]) / "SCP-A1-Source" / "run" / "game"
    output = args.out.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("请选择新的或空的录制目录")
    process = wait_for_game((game / "SCP-A1.exe").resolve(), args.timeout)
    recorder = Recorder(output, game, "QC000101010111H", args.width, args.height)
    try:
        recorder.prepare()
        recorder.attach(process, timeout=args.timeout)
        try:
            while process.poll() is None:
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
    finally:
        try:
            metadata = recorder.finish()
        finally:
            process.close()
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    return 1 if metadata.get("error") else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
