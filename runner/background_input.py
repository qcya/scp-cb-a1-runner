"""Deliver only key and client-pointer events to the game-owned input mailbox."""
import os
from pathlib import Path
import struct
import time

from win_input import SCANS, WinInput, canonical


class BackgroundInput(WinInput):
    def __init__(self, game, size, frame_reader, running):
        self.path = Path(game) / 'CB-live-input.bin'
        self.pending = self.path.with_suffix('.new')
        self.ack = self.path.with_name('CB-live-ack.txt')
        self.loading_prompt = self.path.with_name('CB-loading.tsv')
        self.last_loading_tick = -1
        self.world_render_size = size
        self.frame_reader = frame_reader
        self.running = running
        self.frame_timeout = 2.0
        self.hand_timeout = 1.6
        self.held = set()
        self.buttons = set()
        self.last_left_down = float('-inf')
        self.look_probe = self.cursor_probe = None
        self.position = tuple(v // 2 for v in size)
        self.motion = (0, 0)
        self.sequence = 0
        self.keys = [0] * 67
        self.mouse = [0] * 4
        self.burst = (0,0,0)
        self.burst_epoch = 0
        self.burst_started = 0.0
        self.publish()

    def publish(self):
        self.sequence += 1
        packet = struct.pack('<80i', self.sequence, *self.position, *self.motion,
                             *self.keys, *self.mouse, *self.burst, self.burst_epoch)
        self.pending.write_bytes(packet)
        deadline = time.monotonic() + 0.25
        while True:
            try:
                os.replace(self.pending, self.path)
                return
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.005)

    def continue_loading(self, token):
        if not token:
            return None
        try:
            owner, value = self.loading_prompt.read_text('ascii').split()
            tick = int(value)
        except (OSError, UnicodeError, ValueError):
            return None
        if owner != token or tick <= self.last_loading_tick:
            return None
        self.release_all()
        self.tap('space')
        self.last_loading_tick = tick
        return tick

    def foreground(self):
        return self.running()

    def _ready(self):
        if not self.running():
            raise InterruptedError('Background game process exited')

    def _set(self, state, events, name, code, down):
        if down == (name in state):
            return
        if down:
            self._ready()
            events[code] += 3
            state.add(name)
        else:
            events[code] -= 1
            state.remove(name)
        self.publish()

    def key(self, name, down):
        name = canonical(name)
        self._set(self.held, self.keys, name, SCANS[name], down)

    def set_keys(self, names):
        wanted = {canonical(name) for name in names}
        self._ready()
        if wanted == self.held:
            return
        for name in sorted(self.held - wanted):
            self.keys[SCANS[name]] -= 1
        for name in sorted(wanted - self.held):
            self.keys[SCANS[name]] += 3
        self.held = wanted
        self.publish()

    def world_burst(self, kind, target, door_open=False):
        request = (kind, target, int(door_open))
        now = time.monotonic()
        if request != self.burst or kind and now-self.burst_started>1.01:
            self.burst = request
            self.burst_epoch += 1
            self.burst_started = now
            self.publish()

    def release_all(self):
        self.world_burst(0,0)
        super().release_all()

    def mouse_down(self, button='left'):
        index = ('left', 'right', 'middle').index(button) + 1
        self._set(self.buttons, self.mouse, button, index, True)
        if button == 'left':
            self.last_left_down = time.monotonic()

    def mouse_up(self, button='left'):
        index = ('left', 'right', 'middle').index(button) + 1
        self._set(self.buttons, self.mouse, button, index, False)

    def wait_for_input(self):
        deadline = time.monotonic() + self.frame_timeout
        while time.monotonic() < deadline:
            self._ready()
            try:
                if int(self.ack.read_text(encoding='ascii')) >= self.sequence:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.004)
        raise TimeoutError('Background game did not consume the client input')

    def tap(self, name, duration=0.028):
        self.key_down(name)
        try:
            time.sleep(duration)
            self.wait_for_input()
        finally:
            self.key_up(name)
        self.wait_for_input()

    def click(self, button='left', duration=0.028):
        self.mouse_down(button)
        try:
            time.sleep(duration)
            self.wait_for_input()
        finally:
            self.mouse_up(button)
        self.wait_for_input()

    def click_target(self, kind, game_directory, duration=0.078):
        return super().click_target(kind,game_directory,duration)

    def physical_movement(self):
        snapshot = self.frame_reader()
        if snapshot is None or snapshot.input_keys is None:
            return set()
        return {name for name in ('w', 'a', 's', 'd', 'shift') if snapshot.input_keys[name]}

    def client_size(self):
        return self.world_render_size

    def cursor(self):
        return self.position

    def cursor_visible(self):
        return True

    def observe_look(self, *args):
        return None

    def mouse_move(self, dx, dy):
        self._ready()
        self.motion = (self.motion[0] + int(dx), self.motion[1] + int(dy))
        self.publish()

    def move_cursor(self, x, y, duration=0.16):
        width, height = self.client_size()
        if not 0 <= x < width or not 0 <= y < height:
            raise ValueError(f'Point {(x, y)} falls outside client {(width, height)}')

        def place(_previous, position):
            self.position = position
            self.publish()

        self._motion(self.cursor(), (round(x), round(y)), min(duration,0.11), place)
