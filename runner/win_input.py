"""Native Windows keyboard, mouselook and pointer input for SCP-CB 1.3.11.

No window messages or writes to the game process. Windowed mode, the stock
bindings and client-size rendering are the defaults for the filming build.
"""
import atexit
import ctypes as ct
from ctypes import wintypes as wt
import math
import os
from pathlib import Path
import time


SCANS = {
    **dict(zip("1234567890", range(0x02, 0x0c))),
    **dict(zip("qwertyuiop", range(0x10, 0x1a))),
    **dict(zip("asdfghjkl", range(0x1e, 0x27))),
    **dict(zip("zxcvbnm", range(0x2c, 0x33))),
    "escape": 1, "backspace": 14, "tab": 15, "enter": 28, "ctrl": 29,
    "shift": 42, "space": 57, "f8": 66,
}
ALIASES = {
    "forward": "w", "back": "s", "backward": "s", "left": "a", "right": "d",
    "sprint": "shift", "blink": "space", "crouch": "ctrl", "inventory": "tab",
    "esc": "escape", "pointer": "f8",
}
BUTTONS = {"left": (0x02, 0x04), "right": (0x08, 0x10), "middle": (0x20, 0x40)}


def eased_positions(x0, y0, x1, y1, steps):
    """Minimum-jerk interpolation; rounding never loses the last pixel."""
    for step in range(1, steps + 1):
        t = step / steps
        fraction = t**3 * (10 + t * (-15 + 6 * t))
        yield round(x0 + (x1 - x0) * fraction), round(y0 + (y1 - y0) * fraction)


def inventory_center(slot, width, height):
    if not 0 <= slot < 10:
        raise ValueError("inventory slot must be 0..9")
    return (width // 2 - 245 + 35 + 105 * (slot % 5),
            height // 2 - 70 + 35 + 140 * (slot // 5))


def canonical(key):
    key = key.lower()
    key = ALIASES.get(key, key)
    if key not in SCANS:
        raise ValueError(f"Unsupported key {key!r}")
    return key


class Mouse(ct.Structure):
    _fields_ = [("dx", ct.c_int32), ("dy", ct.c_int32), ("data", ct.c_uint32),
                ("flags", ct.c_uint32), ("time", ct.c_uint32), ("extra", ct.c_size_t)]


class Keyboard(ct.Structure):
    _fields_ = [("vk", ct.c_uint16), ("scan", ct.c_uint16), ("flags", ct.c_uint32),
                ("time", ct.c_uint32), ("extra", ct.c_size_t)]


class PacketFields(ct.Union):
    _fields_ = [("mouse", Mouse), ("keyboard", Keyboard)]


class Packet(ct.Structure):
    _fields_ = [("type", ct.c_uint32), ("data", PacketFields)]


class CursorInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("flags", wt.DWORD),
                ("cursor", wt.HANDLE), ("position", wt.POINT)]


def _user32():
    if os.name != "nt":
        raise OSError("The native input driver requires Windows.")
    u = ct.WinDLL("user32", use_last_error=True)
    # Physical client coordinates on mixed-DPI, multi-monitor desktops.
    try:
        u.SetProcessDpiAwarenessContext.argtypes = [wt.HANDLE]
        u.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    except AttributeError:
        u.SetProcessDPIAware()
    sig = {
        "GetForegroundWindow": ([], wt.HWND),
        "GetWindowTextW": ([wt.HWND, wt.LPWSTR, ct.c_int], ct.c_int),
        "GetWindowThreadProcessId": ([wt.HWND, ct.POINTER(wt.DWORD)], wt.DWORD),
        "GetKeyboardLayout": ([wt.DWORD], wt.HANDLE),
        "MapVirtualKeyExW": ([wt.UINT, wt.UINT, wt.HANDLE], wt.UINT),
        "GetClientRect": ([wt.HWND, ct.POINTER(wt.RECT)], wt.BOOL),
        "ClientToScreen": ([wt.HWND, ct.POINTER(wt.POINT)], wt.BOOL),
        "ScreenToClient": ([wt.HWND, ct.POINTER(wt.POINT)], wt.BOOL),
        "GetCursorPos": ([ct.POINTER(wt.POINT)], wt.BOOL),
        "GetCursorInfo": ([ct.POINTER(CursorInfo)], wt.BOOL),
        "SetCursorPos": ([ct.c_int, ct.c_int], wt.BOOL),
        "GetAsyncKeyState": ([ct.c_int], ct.c_short),
        "SendInput": ([ct.c_uint, ct.POINTER(Packet), ct.c_int], ct.c_uint),
    }
    for name, (args, result) in sig.items():
        fn = getattr(u, name)
        fn.argtypes = args
        fn.restype = result
    return u


class WinInput:
    cursor_x_sign = 1
    cursor_y_sign = 1
    cursor_probe = None
    switches_without_motion = 0
    feedback_degrees = 0.0

    def __init__(self, title="SCP - Containment Breach", hwnd=None):
        self.u = _user32()
        self.hwnd = hwnd or self.u.GetForegroundWindow()
        actual = ct.create_unicode_buffer(512)
        self.u.GetWindowTextW(self.hwnd, actual, len(actual))
        if not hwnd and title.casefold() not in actual.value.casefold():
            raise RuntimeError(f"Focus the game first. The foreground title is {actual.value!r}")
        self.held = set()
        self.buttons = set()
        self.last_left_down = float("-inf")
        self.use_cursor_steps = False
        self.look_probe = None
        self.world_render_size = None
        self.hand_timeout = .7
        self.frame_timeout = 0.0
        self.frame_reader = None
        atexit.register(self.release_all)

    def foreground(self):
        return self.u.GetForegroundWindow() == self.hwnd

    def _ready(self):
        if (self.u.GetAsyncKeyState(0x7b) & 0x8000) or not self.foreground():
            self.release_all()
            raise InterruptedError("Input stopped: focus lost or F12 pressed.")

    def _send(self, packet):
        if self.u.SendInput(1, ct.byref(packet), ct.sizeof(Packet)) != 1:
            raise OSError("Windows could not deliver input. Check foreground and privilege levels.")

    def frames(self, count=1, predicate=None):
        """In diagnostic mode allow the actual game loop to sample held inputs."""
        if self.frame_reader is None:
            return None
        deadline = time.monotonic() + self.frame_timeout * max(1, count)
        first = self.frame_reader()
        sequence = first.sequence if first else -1
        seen = 0
        while time.monotonic() < deadline:
            self._ready()
            snapshot = self.frame_reader()
            if snapshot and snapshot.sequence != sequence:
                seen += 1
                sequence = snapshot.sequence
                if seen >= count and (predicate is None or predicate(snapshot)):
                    return snapshot
            time.sleep(.018)
        raise TimeoutError("Game did not sample the held input before the render-stall timeout")

    def key(self, name, down):
        name = canonical(name)
        if name in ("f8", "tab", "escape"):
            self.look_probe = self.cursor_probe = None
        if down:
            self._ready()
        if down == (name in self.held):
            return
        data = Keyboard(0, SCANS[name], 0x08 | (0 if down else 0x02), 0, 0)
        self._send(Packet(1, PacketFields(keyboard=data)))
        (self.held.add if down else self.held.discard)(name)

    def key_down(self, name):
        self.key(name, True)

    def key_up(self, name):
        self.key(name, False)

    def tap(self, name, duration=0.045):
        self.key_down(name)
        try:
            time.sleep(duration)
            self.frames()
        finally:
            self.key_up(name)

    def physical_movement(self):
        defaults = {'w': 0x57, 'a': 0x41, 's': 0x53, 'd': 0x44, 'shift': 0xA0}
        thread = self.u.GetWindowThreadProcessId(self.hwnd, None)
        layout = self.u.GetKeyboardLayout(thread)
        down = set()
        for name, fallback in defaults.items():
            # Blitz and SendInput bind physical scan codes. On a French layout
            # the scan code labelled W here maps to Z for GetAsyncKeyState.
            vk = self.u.MapVirtualKeyExW(SCANS[name], 3, layout) if layout else 0
            if self.u.GetAsyncKeyState(vk or fallback) & 0x8000:
                down.add(name)
        return down

    def set_keys(self, names):
        wanted = {canonical(name) for name in names}
        self._ready()
        # Windows/Wine can clear an injected key (focus/IME). Our own ledger
        # alone cannot prove that the actual game still sees W or Shift.
        if wanted & self.held:
            physical = self.physical_movement()
            for key in ("w", "a", "s", "d", "shift"):
                if key in wanted and key in self.held and key not in physical:
                    self.held.discard(key)
        for name in sorted(self.held - wanted):
            self.key_up(name)
        for name in sorted(wanted - self.held):
            self.key_down(name)

    def mouse_down(self, button="left"):
        self._ready()
        self.look_probe = self.cursor_probe = None
        if button not in self.buttons:
            self._send(Packet(0, PacketFields(mouse=Mouse(0, 0, 0, BUTTONS[button][0], 0, 0))))
            self.buttons.add(button)
            if button == "left":
                self.last_left_down = time.monotonic()

    def mouse_up(self, button="left"):
        if button in self.buttons:
            self._send(Packet(0, PacketFields(mouse=Mouse(0, 0, 0, BUTTONS[button][1], 0, 0))))
            self.buttons.discard(button)

    def click(self, button="left", duration=0.055):
        self.mouse_down(button)
        try:
            time.sleep(duration)
            self.frames()
        finally:
            self.mouse_up(button)
        self.frames()

    def release_all(self):
        for name in tuple(self.held):
            self.key_up(name)
        for button in tuple(self.buttons):
            self.mouse_up(button)

    def client_size(self):
        rect = wt.RECT()
        if not self.u.GetClientRect(self.hwnd, ct.byref(rect)):
            raise ct.WinError(ct.get_last_error())
        return rect.right - rect.left, rect.bottom - rect.top

    def cursor(self):
        pos = wt.POINT()
        if not self.u.GetCursorPos(ct.byref(pos)) or not self.u.ScreenToClient(self.hwnd, ct.byref(pos)):
            raise ct.WinError(ct.get_last_error())
        return pos.x, pos.y

    def cursor_visible(self):
        info = CursorInfo()
        info.size = ct.sizeof(info)
        if not self.u.GetCursorInfo(ct.byref(info)):
            raise ct.WinError(ct.get_last_error())
        return bool(info.flags & 1)

    def _motion(self, start, end, duration, output):
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("duration must be finite and nonnegative")
        steps = max(1, math.ceil(duration * 120))
        started = time.perf_counter()
        last = start
        for i, p in enumerate(eased_positions(*start, *end, steps), start=1):
            delay = started + duration * i / steps - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self._ready()
            if last != p:
                output(last, p)
                last = p

    def observe_look(self, sequence, yaw, pitch, dx, dy, enabled, invert_y=False):
        """Switch only after repeated large, same-direction turns on live game frames fail."""
        if not enabled or self.buttons or "f8" in self.held or max(abs(dx), abs(dy)) < 24:
            self.look_probe = self.cursor_probe = None
            return False
        axis = "yaw" if abs(dx) >= abs(dy) else "pitch"
        angle, delta = (yaw, dx) if axis == "yaw" else (pitch, dy)
        direction = (axis, delta > 0)
        now = time.monotonic()
        # MouseLook turns yaw against MouseXSpeed, and vertical direction
        # depends on the game's invert setting. Let axis calibration resolve a
        # reversed cursor before trying the other Windows input method.
        expected = -dx if axis == "yaw" else (-dy if invert_y else dy)
        sign = 1 if expected > 0 else -1
        if self.use_cursor_steps:
            calibration = self._check_cursor_direction(sequence, axis, angle, expected, now)
            if calibration:
                self.look_probe = None
                return calibration
        if axis == 'pitch' and sign * angle >= 69.99:
            self.look_probe = None
            return False
        if self.look_probe is not None:
            previous, initial, other_initial, requested, last_time, active_time, count = self.look_probe
            if sequence == previous:
                return False
            if sequence > previous and direction == requested:
                movement = (angle - initial + 180) % 360 - 180
                other_angle = pitch if axis == 'yaw' else yaw
                other_movement = (other_angle - other_initial + 180) % 360 - 180
                if abs(movement) >= .35:
                    self.feedback_degrees = max(0.0, self.feedback_degrees + movement * sign)
                    if self.feedback_degrees >= 2:
                        self.switches_without_motion = 0
                        self.feedback_degrees = 0.0
                if abs(movement) < .35 and abs(other_movement) < .35:
                    count += 1
                    active_time += min(.2, max(0.0, now-last_time))
                    self.look_probe = (sequence,initial,other_initial,requested,now,active_time,count)
                    frames, seconds = (20,2.4) if self.use_cursor_steps else (6,.8)
                    if count >= frames and active_time >= seconds and self.switches_without_motion < 2:
                        self.use_cursor_steps = not self.use_cursor_steps
                        self.switches_without_motion += 1
                        self.feedback_degrees = 0.0
                        self.look_probe = self.cursor_probe = None
                        return True
                    return False
        self.look_probe = (sequence,angle,pitch if axis == 'yaw' else yaw,direction,now,0.0,1)
        return False

    def _check_cursor_direction(self, sequence, axis, angle, expected, now):
        sign = 1 if expected > 0 else -1
        flipped = self.cursor_x_sign < 0 if axis == 'yaw' else self.cursor_y_sign < 0
        if flipped:
            self.cursor_probe = None
            return False
        wrong_frames, wrong_degrees, active_time = 0, 0.0, 0.0
        if self.cursor_probe is not None:
            prev_seq, prev_axis, prev_angle, prev_sign, last_time, frames, degrees, duration = self.cursor_probe
            if sequence == prev_seq:
                return False
            if sequence > prev_seq and axis == prev_axis and sign == prev_sign:
                movement = ((angle - prev_angle + 180) % 360 - 180) * sign
                # The engine clips pitch at ±70°. A reversed axis already on
                # that stop has no remaining wrong-way travel to measure.
                stuck_at_limit = (axis == 'pitch' and sign * angle <= -69.99
                                  and abs(angle - prev_angle) < .01)
                if movement <= -.25 or stuck_at_limit:
                    wrong_frames = frames + 1
                    wrong_degrees = degrees + max(0.0, -movement)
                    active_time = duration + min(.2, max(0.0, now - last_time))
                    reversed_travel = wrong_frames >= 6 and wrong_degrees >= 15 and active_time >= .5
                    clamped = stuck_at_limit and wrong_frames >= 10 and active_time >= 1.2
                    if reversed_travel or clamped:
                        if axis == 'yaw':
                            self.cursor_x_sign = -1
                        else:
                            self.cursor_y_sign = -1
                        self.cursor_probe = None
                        return axis
                elif movement < .25:
                    wrong_frames, wrong_degrees, active_time = frames, degrees, duration
        self.cursor_probe = (sequence, axis, angle, sign, now, wrong_frames, wrong_degrees, active_time)
        return False

    def mouse_move(self, dx, dy):
        self._ready()
        dx, dy = int(dx), int(dy)
        if not (dx or dy):
            return
        if self.use_cursor_steps:
            # The game can recenter between two samples. Read the Windows
            # desktop cursor again for every eased step, including on other monitors.
            point = wt.POINT()
            if not self.u.GetCursorPos(ct.byref(point)) or not self.u.SetCursorPos(point.x + self.cursor_x_sign * dx, point.y + self.cursor_y_sign * dy):
                raise ct.WinError(ct.get_last_error())
            return
        self._send(Packet(0, PacketFields(mouse=Mouse(dx, dy, 0, 0x01, 0, 0))))

    def look(self, dx, dy, duration=0.16):
        self._motion((0, 0), (round(dx), round(dy)), duration,
                     lambda prev, pos: self.mouse_move(pos[0] - prev[0], pos[1] - prev[1]))

    def move_cursor(self, x, y, duration=0.16):
        self._ready()
        x, y = round(x), round(y)
        w, h = self.client_size()
        if not 0 <= x < w or not 0 <= y < h:
            raise ValueError(f"Point {(x, y)} falls outside client {(w, h)}")
        origin = wt.POINT()
        if not self.u.ClientToScreen(self.hwnd, ct.byref(origin)):
            raise ct.WinError(ct.get_last_error())

        def place(_prev, pos):
            if not self.u.SetCursorPos(origin.x + pos[0], origin.y + pos[1]):
                raise ct.WinError(ct.get_last_error())

        self._motion(self.cursor(), (x, y), duration, place)

    def inventory_slot(self, slot):
        cw, ch = self.client_size()
        if self.world_render_size is None:
            return inventory_center(slot, cw, ch)
        width, height = self.world_render_size
        x, y = inventory_center(slot, width, height)
        scale = ch / height
        return round((cw - width*scale)/2 + x*scale), round(y*scale)

    def ui_cursor(self, visible):
        self.key("pointer", visible)

    def world_click(self, x, y, duration=0.17):
        self.ui_cursor(True)
        try:
            time.sleep(0.055)
            if not self.cursor_visible():
                return False
            self.move_cursor(x, y, duration)
            self.click()
            return True
        finally:
            self.ui_cursor(False)

    def click_target(self, kind, game_directory, duration=0.17):
        """Wait for the game to identify the visible target; then click its hand."""
        if kind not in {"item", "button"}:
            raise ValueError("kind must be item or button")
        path = Path(game_directory) / "CB-hand.tsv"

        def sample():
            try:
                with path.open("r", encoding="ascii") as stream:
                    parts = stream.readline().strip().split("\t")
                frame, width, height, bx, by, ix, iy = map(int, parts)
                return frame, width, height, (bx, by) if kind == "button" else (ix, iy)
            except (ValueError, OSError):
                return None

        prior = sample()
        self.ui_cursor(True)
        try:
            deadline = time.monotonic() + self.hand_timeout
            while time.monotonic() < deadline:
                self._ready()
                data = sample()
                if data and (not prior or prior[0] != data[0]) and self.cursor_visible():
                    frame, w, h, target = data
                    if min(target) >= 0:
                        self.world_render_size = (w, h)
                        cw, ch = self.client_size()
                        # Map logical render pixels to physical client pixels.
                        scale = ch / h
                        mapped = (round((cw - w * scale) / 2 + target[0] * scale),
                                  round(target[1] * scale))
                        self.move_cursor(*mapped, duration)
                        # If the hand disappears while we move, release the clutch without a click.
                        current = sample()
                        if current and current[2] == h and min(current[3]) >= 0 and all(
                                abs(a - b) <= 12 for a, b in zip(target, current[3])):
                            self.click()
                            return True
                time.sleep(0.008)
            return False
        finally:
            self.ui_cursor(False)
