"""Capture one foreground Windows SCP-A1.exe from a runner-owned game directory."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from recording import Desktop, Recorder, winfunc
from dialogue_integrity import verify_audio
from record_media import native_start
from runner_core import confirmed_opening, confirmed_settings, tape_status
from steam_run import route_file
from verify_run import result


def active_token(game, seed):
    try:
        fields = (game / 'CB-newrun-status.tsv').read_text('ascii').strip().split('\t')
    except (OSError, UnicodeError):
        return None
    if len(fields) != 5 or (fields[1], fields[2], fields[3].lower(), fields[4]) != (seed, '0', 'safe', 'start'):
        return None
    token = fields[0]
    if len(token) == 32 and all(c in '0123456789abcdef' for c in token):
        return token
    return None


def archived_finish(game, seed, token, timeout=8, *, early_106=False, without_008=False):
    """Only the immutable runner archive for the observed process may certify its clip."""
    if token is None:
        return None
    deadline = time.monotonic() + timeout
    while True:
        for launch in (game.parent / 'attempts').glob('*/launch.json'):
            try:
                attempt = launch.parent
                if json.loads(launch.read_text('utf-8')).get('run_token') != token:
                    continue
                if (attempt / 'failure.txt').exists():
                    return None
                for name in ('result.json', 'reference-candidate.json'):
                    path = attempt / name
                    if path.exists():
                        break
                else:
                    continue
                proof = json.loads(path.read_text('utf-8'))
                if (proof.get('run_token'), proof.get('seed'), proof.get('ending'),
                    proof.get('one_life'), proof.get('loaded_saves')) != (token, seed, 'A1', True, 0):
                    continue
                if proof.get('strategy','standard') != ('early_106' if early_106 else 'standard'):
                    continue
                if proof.get('native_008_absent', False) is not without_008:
                    continue
                _, elapsed = result(attempt / 'CB-race.tsv', seed)
                if (elapsed != proof.get('wall_ms') or native_start(attempt, seed, elapsed) is None
                        or tape_status(attempt)[:2] != ['finished', token]):
                    continue
                confirmed_settings(attempt, seed, token, perfect_rng=proof.get('perfect_rng',True))
                confirmed_opening(attempt, seed, token)
                verify_audio(attempt / 'CB-gate-audio.tsv', seed, token)
                return attempt, elapsed, proof
            except (OSError, UnicodeError, ValueError, KeyError, TypeError):
                # The runner copies the receipts after its game process exits.
                continue
        if time.monotonic() >= deadline:
            return None
        time.sleep(.15)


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


def wait_for_game(binary, timeout, launcher=None):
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
        if launcher is not None and launcher.poll() is not None:
            raise RuntimeError(f"运行器在游戏窗口出现前已退出（退出码 {launcher.returncode}）")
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


def launch_command(game, steam_dir, early_106, early_seed):
    entry = Path(__file__).resolve().parents[1] / 'runner' / '__main__.py'
    command = [sys.executable, str(entry), '--work', str(game.parent.parent)]
    if steam_dir:
        command.extend(['--game', str(steam_dir.resolve())])
    if early_seed:
        command.extend(['--early-106-seed', early_seed])
    elif early_106:
        command.append('--early-106')
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, help="运行器工作副本中的 game 目录")
    parser.add_argument("--out", required=True, type=Path, help="本次录制的空输出目录")
    parser.add_argument("--launch", action="store_true", help="录制器准备好后自动启动本仓库的运行器")
    parser.add_argument("--early-106", action="store_true", help="选择从原始种子陷坑解除封锁的实验路线")
    parser.add_argument("--early-106-seed", metavar="SEED", help="选择指定缺 008 候选的录制与回执")
    parser.add_argument("--steam-dir", type=Path, help="与 --launch 同用，指定 Steam 安装的游戏目录")
    parser.add_argument("--timeout", type=int, default=900, help="等待游戏窗口的秒数")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    args = parser.parse_args()
    if os.name != "nt" or sys.version_info < (3, 11):
        parser.error("录制辅助工具需要 Windows 和 Python 3.11 或更高版本")
    if min(args.timeout, args.width, args.height) <= 0:
        parser.error("时间和画面尺寸须为正数")
    game = (args.game or Path(os.environ["LOCALAPPDATA"]) / "SCP-A1-Source" / "run" / "game").resolve()
    if args.steam_dir and not args.launch:
        parser.error("--steam-dir 需要与 --launch 一起使用")
    if args.launch and (game.name.casefold(), game.parent.name.casefold()) != ('game', 'run'):
        parser.error("自动启动时工作副本的路径应以 run\\game 结尾")
    output = args.out.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("请选择新的或空的录制目录")
    seed = json.loads(route_file(args.early_106_seed).read_text("utf-8"))["seed"]
    early = args.early_106 or bool(args.early_106_seed)
    recorder = Recorder(output, game, seed, args.width, args.height)
    recorder.prepare()
    process = None
    token = None
    launcher = None
    try:
        print("录制器已就绪，正在等游戏窗口。", flush=True)
        if args.launch:
            command = launch_command(game, args.steam_dir, early, args.early_106_seed)
            launcher = subprocess.Popen(command)
        process = wait_for_game((game / "SCP-A1.exe").resolve(), args.timeout, launcher)
        recorder.attach(process, timeout=args.timeout)
        try:
            while process.poll() is None:
                if token is None:
                    token = active_token(game, seed)
                    if token is not None:
                        recorder.metadata['seed'] = seed
                time.sleep(0.1)
        except KeyboardInterrupt:
            token = None
    finally:
        try:
            metadata = recorder.finish(archived_proof=lambda: archived_finish(
                game, seed, token, early_106=early, without_008=bool(args.early_106_seed)))
        finally:
            if process is not None:
                process.close()
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    if launcher is not None:
        # A first reference take still has a mandatory independent replay.
        runner_status = launcher.wait()
        if runner_status:
            return runner_status
    return 1 if metadata.get("error") or (args.launch and not metadata.get("clip")) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
