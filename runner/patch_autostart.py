"""Hook an explicit one-shot request into SCP-CB 1.3.11's normal NEW GAME button."""
from pathlib import Path
import argparse
import os
import tempfile

from patch_pointer import replace_once

MARK = "; One-shot new game request for filming"


def patch_text(source):
    if MARK in source:
        return source
    old = next((line for line in source.splitlines() if line.startswith("Global RandomSeed$")), None)
    if old is None:
        raise ValueError("Cannot find RandomSeed declaration")
    source = replace_once(source, old, old + "\n" + MARK +
                          "\nGlobal FilmLaunchPending%, FilmLaunchToken$, FilmLaunchDifficulty%\n")
    old = "Function UpdateMainMenu()"
    source = replace_once(source, old, old + """
    If MainMenuTab = 0 And FileType("CB-newrun.txt") = 1 Then
        Local rq% = ReadFile("CB-newrun.txt")
        If rq <> 0 Then
            Local filmSeed$ = ReadLine(rq)
            FilmLaunchToken = ReadLine(rq)
            Local filmDifficulty$ = "safe"
            If Not Eof(rq) Then filmDifficulty = Lower(ReadLine(rq))
            CloseFile rq
            DeleteFile "CB-newrun.txt"
            If Len(filmSeed) > 0 And Len(filmSeed) <= 15 And Len(FilmLaunchToken) = 32 And (filmDifficulty = "safe" Or filmDifficulty = "keter") Then
                RandomSeed = filmSeed
                SelectedMap = ""
                IntroEnabled = False
                FilmLaunchDifficulty = SAFE
                If filmDifficulty = "keter" Then FilmLaunchDifficulty = KETER
                SelectedDifficulty = difficulties(FilmLaunchDifficulty)
                CurrSave = "CB-" + Left(FilmLaunchToken, 10)
                MainMenuTab = 1
                FilmLaunchPending = True
            EndIf
        EndIf
    EndIf
""")
    old = 'If DrawButton(x + 420 * MenuScale, y + height + 20 * MenuScale, 160 * MenuScale, 70 * MenuScale, "START", False) Then'
    source = replace_once(source, old, old.replace(") Then", ") Or FilmLaunchPending Then"))
    old = "\t\t\t\t\tInitNewGame()\n\t\t\t\t\tMainMenuOpen = False"
    source = replace_once(source, old, old + r"""
                    If FilmLaunchPending Then
                        Local filmRoom$ = ""
                        If PlayerRoom <> Null Then filmRoom = PlayerRoom\RoomTemplate\Name
                        Local st% = WriteFile("CB-newrun-status.tsv")
                        If st <> 0 Then
                            WriteLine st, FilmLaunchToken + Chr(9) + RandomSeed + Chr(9) + Str(IntroEnabled) + Chr(9) + SelectedDifficulty\name + Chr(9) + filmRoom
                            CloseFile st
                        EndIf
                        FilmLaunchPending = False
                    EndIf""")
    old = "If percent <> 100 Then Exit"
    source = replace_once(source, old, old +
                          '\n\t\tIf FilmLaunchPending Or FileType("CB-newrun.txt") = 1 Then Exit')
    return source


def apply(path):
    path = Path(path)
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    source = raw.decode("latin-1").replace("\r\n", "\n")
    patched = patch_text(source)
    if source != patched:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write((patched.replace("\n", "\r\n") if crlf else patched).encode("latin-1"))
            draft = Path(tmp.name)
        try:
            os.replace(draft, path)
        finally:
            draft.unlink(missing_ok=True)
    return source != patched


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("menu_bb", type=Path)
    print("Patched" if apply(parser.parse_args().menu_bb) else "Already applied")
