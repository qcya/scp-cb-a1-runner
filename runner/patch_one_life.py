"""Keep the normal menus and prohibit every stock save or load path in the automation build."""
from pathlib import Path
import re


def _replace(text, old, new, count):
    if text.count(new)==count:
        return text
    if text.count(old)!=count:
        raise ValueError('Unexpected one-life source anchor: '+old.strip())
    return text.replace(old,new)


def apply(game):
    game=Path(game)
    for name in ('Main.bb','Menu.bb','Save.bb'):
        path=game/name
        raw=path.read_bytes()
        source=raw.decode('latin1').replace('\r\n','\n')
        if name=='Save.bb':
            for func,action in [('SaveGame','save'),('LoadGame','load'),('LoadGameQuick','quick load')]:
                rejected=f'CBOneLifeReject("{action}")'
                if rejected in source:
                    continue
                pattern=rf'(?m)^(Function {func}\(file\$\))(?:(?:\n[ \t]*)CBRaceArmed[ \t]*=[ \t]*False)?'
                repl=f'\\1\n\t{rejected}\n\tCBRaceArmed=False\n\tReturn'
                source,n=re.subn(pattern,repl,source)
                if n!=1:raise ValueError('Unexpected save/load entry: '+func)
        elif name=='Main.bb':
            source=_replace(source,'KeyHit(KEY_SAVE)','CBOneLifeSaveKey()',1)
            for title,count,action in [('Load Game',2,'load menu'),('Save & Quit',1,'save and quit')]:
                marker=f'CBOneLifeReject("{action}") : Return'
                if source.count(marker)==count:continue
                pattern=r'(?m)^([ \t]*If DrawButton\([^\n]*"'+re.escape(title)+r'"\) Then)[ \t]*$'
                source,n=re.subn(pattern,r'\1\n\t\t\t\t\t\t'+marker,source)
                if n!=count: raise ValueError('Unexpected pause/death menu: '+title)
        else:
            marker='CBOneLifeReject("load slot") : Return'
            if marker not in source:
                # Only the file slot's Load button calls LoadEntities. The
                # separate Load Game navigation tab and custom maps stay intact.
                pattern=r'(?m)^([ \t]*If DrawButton\([^\n]*"Load", False\) Then)\n([ \t]*LoadEntities\(\))'
                source,n=re.subn(pattern,r'\1\n\t\t\t\t\t\t\t\t\t'+marker+r'\n\2',source)
                if n!=1:raise ValueError('Unexpected saved-game selection menu')
        result=source.replace('\n','\r\n' if b'\r\n' in raw else '\n').encode('latin1')
        if result!=raw:path.write_bytes(result)
