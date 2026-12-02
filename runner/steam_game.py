"""Find an installed SCP-CB Steam legacy-speedrunning asset directory, read-only."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import re


APP_ID = '2178380'
BRANCH = 'v1.3.11-speedrunning'
VERIFIED_BUILD = '26954627'
MANIFEST = 'appmanifest_' + APP_ID + '.acf'
# Developer's legacy-speedrunning tree at ccf7283343c9004a7833910769cc3eefe8190deb.
FINGERPRINTS = {
    'Data/rooms.ini': 'b37b9941b4ac590c86643e95e202345c557413d11b0e9c2919ba0c4d39cb7922',
    'GFX/map/room2closets_opt.rmesh': '7decebe52169d6dc5c96db3f962d8f1e5c3b1dbc12c66f1127b477e54a54f591',
    'GFX/map/gatea_opt.rmesh': '20f7e4fc8b06da66d7698d405f925e1d8bff5905e0e99535b44345602269935d',
}
FILES = ('defaults.ini', 'Data/events.ini', 'GFX/items/gasmask.b3d', 'GFX/map/914key.x',
         'GFX/map/914knob.x','SFX/Ending/GateA/CI.ogg','SFX/Ending/GateA/EndingA1.ogg',
         'bass.dll','BlitzSteamworks.dll','steam_api.dll')
TOKEN = re.compile(r'\s+|//[^\n]*|"((?:\\.|[^"\\])*)"|([{}])|([^\s{}"]+)')
BRANCH_HINT = f'Steam app {APP_ID} → Properties → Game Versions & Betas → {BRANCH}'


def read_vdf(path: Path) -> dict:
    tokens = []
    for m in TOKEN.finditer(path.read_text('utf-8-sig',errors='replace')):
        if m.group(1) is not None:
            # Valve escapes double quotes and doubled Windows backslashes. Keep other escapes as typed.
            tokens.append(('text',re.sub(r'\\(["\\])',r'\1',m.group(1))))
        elif m.group(2):
            tokens.append((m.group(2),m.group(2)))
        elif m.group(3):
            tokens.append(('text',m.group(3)))
    root={}; parents=[root]; i=0
    while i<len(tokens):
        kind,key=tokens[i];i+=1
        if kind=='}' and len(parents)>1:
            parents.pop();continue
        if kind!='text' or i==len(tokens):
            raise ValueError(f'Invalid Steam VDF structure in {path.name}')
        kind,value=tokens[i];i+=1
        if kind=='{':
            nested={};parents[-1][key.casefold()]=nested;parents.append(nested)
        elif kind=='text':
            parents[-1][key.casefold()]=value
        else:
            raise ValueError(f'Invalid Steam VDF value in {path.name}')
    if len(parents)!=1:
        raise ValueError(f'Unclosed Steam VDF structure in {path.name}')
    return root


def _asset_root(folder: Path) -> Path:
    if not folder.is_dir():
        raise FileNotFoundError(f'Steam game folder does not exist: {folder}')
    # Published ZIP and Steam release layout use a root folder; tolerate a single wrapper in an explicit unpacked copy.
    candidates=[folder]
    if not (folder/'Data').is_dir():
        candidates.extend(child for child in folder.iterdir() if child.is_dir() and (child/'Data').is_dir())
    for candidate in candidates:
        if not (candidate/'Data/rooms.ini').is_file():
            continue
        missing=[name for name in FILES if not (candidate/name).is_file()]
        if missing:
            raise ValueError(f'Missing Steam legacy runtime file {missing[0]}. Select {BRANCH_HINT} and verify installed files.')
        for name,want in FINGERPRINTS.items():
            path=candidate/name
            if not path.is_file():
                raise ValueError(f'Missing Steam legacy resource {name}. Select {BRANCH_HINT}.')
            data=path.read_bytes()
            variants=[data]
            if name.endswith('.ini'):
                lf=data.replace(b'\r\n',b'\n');variants.extend((lf,lf.replace(b'\n',b'\r\n')))
            if not any(hashlib.sha256(v).hexdigest()==want for v in variants):
                raise ValueError(f'Unexpected legacy resource {name}. Select {BRANCH_HINT} and verify installed files.')
        return candidate.resolve()
    raise ValueError(f'No SCP-CB legacy Data folder in {folder}. Select {BRANCH_HINT}.')


def _apps_folder(path: Path) -> Path:
    return path if path.name.casefold()=='steamapps' else path/'steamapps'


def _library_roots():
    for key in ('STEAM_PATH','STEAM_LIBRARY'):
        if os.environ.get(key):
            yield Path(os.environ[key]).expanduser()
    if os.name=='nt':
        import winreg
        for hive,name,field in ((winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam','SteamPath'),
                                (winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\Valve\Steam','InstallPath')):
            for view in (0,winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive,name,0,winreg.KEY_READ|view) as k:
                        yield Path(winreg.QueryValueEx(k,field)[0])
                except OSError:
                    continue
        for key in ('ProgramFiles(x86)','ProgramFiles'):
            if os.environ.get(key):
                yield Path(os.environ[key])/'Steam'
    else:
        home=Path.home()
        yield home/'.local/share/Steam'
        yield home/'.steam/steam'
        yield home/'.var/app/com.valvesoftware.Steam/.local/share/Steam'
        yield home/'Library/Application Support/Steam'


def _libraries(roots):
    seen=set()
    for root in roots:
        root=_apps_folder(root)
        paths=[root]
        vdf=root/'libraryfolders.vdf'
        if vdf.is_file():
            tree=read_vdf(vdf).get('libraryfolders',{})
            if isinstance(tree,dict):
                for n,entry in tree.items():
                    if n.isdigit():
                        value=entry.get('path') if isinstance(entry,dict) else entry
                        if value:
                            paths.append(_apps_folder(Path(value)))
        for apps in paths:
            key=os.path.normcase(str(apps.resolve()))
            if key not in seen:
                seen.add(key);yield apps


def _from_manifest(manifest: Path, explicit_folder: Path|None=None) -> Path:
    state=read_vdf(manifest).get('appstate',{})
    if state.get('appid')!=APP_ID:
        raise ValueError(f'{manifest.name} does not identify app {APP_ID}')
    name=state.get('installdir','')
    if not name or name in ('.','..') or '/' in name or '\\' in name:
        raise ValueError('Invalid installdir in the Steam app manifest')
    installed=(manifest.parent/'common'/name).resolve()
    if explicit_folder is not None and installed!=explicit_folder.resolve():
        raise ValueError(f'The selected Steam game folder differs from app {APP_ID}: {installed}')
    mounted=state.get('mountedconfig',{})
    user=state.get('userconfig',{})
    mounted_branch=mounted.get('betakey') if isinstance(mounted,dict) else None
    user_branch=user.get('betakey') if isinstance(user,dict) else None
    # MountedConfig describes the actual content; UserConfig can already describe a pending update.
    selected=mounted_branch if mounted_branch is not None else user_branch
    if selected is not None and selected.casefold()!=BRANCH:
        raise ValueError(f'Installed Steam branch is {selected or "public"}. Select {BRANCH_HINT}.')
    if selected is None and state.get('buildid')!=VERIFIED_BUILD:
        # Some Steam clients omit BetaKey. Only independently fingerprinted assets
        # may establish compatibility; never accept a public installation by name alone.
        try:
            return _asset_root(installed)
        except (OSError,ValueError) as e:
            raise ValueError(f'Steam has no verified legacy branch selected. Select {BRANCH_HINT}.') from e
    return _asset_root(installed)


def find_game(explicit: Path|None=None) -> Path:
    """Return read-only, verified Steam legacy data; never download or change branches."""
    if explicit is not None:
        p=Path(explicit).expanduser().resolve()
        if p.is_file() and p.name.casefold()==MANIFEST:
            return _from_manifest(p)
        if p.parent.name.casefold()=='common' and p.parent.parent.name.casefold()=='steamapps':
            manifest=p.parent.parent/MANIFEST
            if manifest.is_file():
                return _from_manifest(manifest,p)
        if (p/'Data').is_dir():
            return _asset_root(p)
        if p.name.casefold()!='steamapps' and not (p/'steamapps').is_dir():
            return _asset_root(p)
        roots=[p]
    else:
        roots=_library_roots()
    errors=[]
    for apps in _libraries(roots):
        manifest=apps/MANIFEST
        if manifest.is_file():
            try:
                return _from_manifest(manifest)
            except (OSError,ValueError) as e:
                errors.append(str(e))
    if errors:
        raise ValueError('\n'.join(errors))
    raise FileNotFoundError(f'Installed Steam app {APP_ID} was not found. Select {BRANCH_HINT}, or supply its game directory explicitly.')
