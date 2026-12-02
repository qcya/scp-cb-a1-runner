"""Release the actual system pointer during an F8-assisted in-world click.

Run against the filming build's Main.bb before compiling. Only presentation
and pointer input routing are changed. Gameplay interaction remains vanilla.
"""
from pathlib import Path
import argparse
import os
import tempfile

MARK = "; Native pickup pointer (CB filming build)"


def replace_once(source, old, new):
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected one 1.3.11 source anchor, found {count}: {old[:64]!r}")
    return source.replace(old, new, 1)


def patch_text(text):
    if MARK in text:
        return text
    if 'VersionNumber$ = "1.3.11"' not in text:
        raise ValueError("Expected SCP-CB 1.3.11 Main.bb")
    old = "Global user_camera_pitch#,"
    text = replace_once(text, old, MARK + "\nGlobal FilmPointerWasDown%, FilmPointerFrame%\n" + old)

    old = "\t\tLocal the_yaw# ="
    text = replace_once(text, old, """\t\t; The normal sampler above drains real mouse motion, even with the pointer loose.
\t\tIf KeyDown(66) Or FilmPointerWasDown Then
\t\t\tmouse_x_speed_1 = 0.0
\t\t\tmouse_y_speed_1 = 0.0
\t\tEndIf
\t\tFilmPointerWasDown = KeyDown(66)
""" + old)
    old = "If (MouseX() > mouse_right_limit) Or (MouseX() < mouse_left_limit) Or (MouseY() > mouse_bottom_limit) Or (MouseY() < mouse_top_limit)"
    if old in text:
        text = replace_once(text, old, "If (Not KeyDown(66)) And (" + old[3:] + ")")
    else:
        # The Steam speedrunning branch also gates recentering on window focus.
        steam_condition = "If handleInput And (" + old[3:] + ")"
        text = replace_once(text, steam_condition, steam_condition.replace('If handleInput', 'If (Not KeyDown(66)) And handleInput'))
    old = "If MenuOpen Or ConsoleOpen Or SelectedDoor <> Null Or InvOpen Or OtherOpen<>Null Or EndingTimer < 0 Then"
    text = replace_once(text, old,
                        "Local filmBX% = -1, filmBY% = -1, filmIX% = -1, filmIY% = -1\n\t"
                        + old.replace("If MenuOpen", "If KeyDown(66) Or MenuOpen"))
    for icon, prefix in (("HandIcon", "B"), ("HandIcon2", "I")):
        sx = "GraphicWidth / 2 + Sin(yawvalue) * (GraphicWidth / 3)"
        sy = "GraphicHeight / 2 - Sin(pitchvalue) * (GraphicHeight / 3)"
        old = f"DrawImage({icon}, {sx} - 32, {sy} - 32)"
        text = replace_once(text, old, f"film{prefix}X = {sx}\n\t\tfilm{prefix}Y = {sy}\n\t\t" + old)

    old = '\tIf DrawHandIcon Then DrawImage(HandIcon, GraphicWidth / 2 - 32, GraphicHeight / 2 - 32)'
    text = replace_once(text, old, """\tIf KeyDown(66) Then
\t\tLocal filmFile% = WriteFile("CB-hand.tsv")
\t\tIf filmFile <> 0 Then
\t\t\tFilmPointerFrame = FilmPointerFrame + 1
\t\t\tWriteLine filmFile, Str(FilmPointerFrame) + Chr(9) + Str(GraphicWidth) + Chr(9) + Str(GraphicHeight) + Chr(9) + Str(filmBX) + Chr(9) + Str(filmBY) + Chr(9) + Str(filmIX) + Chr(9) + Str(filmIY)
\t\t\tCloseFile filmFile
\t\tEndIf
\tEndIf
""" + old)
    return text


def apply(path):
    path = Path(path)
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("latin-1").replace("\r\n", "\n")
    result = patch_text(src)
    if src != result:
        data = (result.replace("\n", "\r\n") if crlf else result).encode("latin-1")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            os.replace(tmp_path, path)
        finally:
            tmp_path.unlink(missing_ok=True)
    return src != result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main_bb", type=Path)
    args = parser.parse_args()
    print("Patched" if apply(args.main_bb) else "Already applied")
