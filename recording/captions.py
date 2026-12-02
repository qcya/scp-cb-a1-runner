"""Build Chinese dialogue captions from a local translation and native voice receipts."""
from configparser import ConfigParser
from pathlib import Path
import re

from record_media import tick_delta


SPEAKERS = (
    ('\\ending\\gatea\\ci.ogg', '混沌分裂者'),
    ('\\ending\\gatea\\franklin.ogg', '广播'),
    ('\\ending\\gatea\\stoprightthere.ogg', '机动特遣队'),
    ('\\scp\\079\\', 'SCP-079'),
    ('\\room\\079\\', 'SCP-079'),
    ('\\room\\storeroom\\escape', 'D级人员'),
    ('\\intro\\guard\\ulgrin\\', '乌尔格林特工'),
    ('\\intro\\scientist\\', '研究员'),
    ('\\mtf\\', '机动特遣队'),
    ('\\intro\\guard\\', '警卫'),
    ('\\room\\intro\\whatthe.ogg', '警卫'),
    ('\\character\\guard\\', '警卫'),
    ('\\alarm\\', '广播'),
)


def cue_text(value):
    value = value.strip().strip('"').strip().lstrip('-–— ').strip()
    if not value or re.fullmatch(r'[\[(（【].*[\])）】]', value):
        return ''
    return value


def translation(path):
    sections = ConfigParser(interpolation=None,strict=False)
    with Path(path).open(encoding='utf-8-sig') as source:
        sections.read_file(source)
    result = {}
    for path in sections.sections():
        source = sections[path]
        name = path.lower().replace('/','\\')
        speaker = ('广播' if source.get('person')=='0' else
                   next((label for fragment,label in SPEAKERS if fragment in name), ''))
        offset = 0
        lines = []
        for number in range(1,source.getint('linesamount',fallback=0)+1):
            elapsed = round(1000*source.getfloat(f'timer{number}',fallback=0))
            text = cue_text(source.get(f'txt{number}', ''))
            if elapsed>0 and text:
                lines.append((offset,offset+elapsed,f'【{speaker}】{text}' if speaker else text))
            offset += max(0,elapsed)
        if lines:
            result[name] = lines
    return result


def dialogue_intervals(receipts, token, start_tick, elapsed_ms, dialogues):
    intervals = []
    for record in Path(receipts).read_text(encoding='ascii').splitlines():
        owner, when, asset = record.split('\t')
        if owner != token:
            raise ValueError('Subtitle receipt belongs to a different game process')
        started = tick_delta(int(when),start_tick)
        for first,last,text in dialogues.get(asset,()):
            a,b = max(0,started+first),min(elapsed_ms,started+last)
            if b > a:
                intervals.append((a,b,text))
    return sorted(intervals)


def ass_time(ms):
    seconds,hundredths = divmod(round(ms/10),100)
    minutes,seconds = divmod(seconds,60)
    hours,minutes = divmod(minutes,60)
    return f'{hours}:{minutes:02}:{seconds:02}.{hundredths:02}'


def write_ass(path, intervals):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Voice,Microsoft YaHei,39,&H00FFFFFF,&H00FFFFFF,&H00141414,&H70000000,0,0,0,0,100,100,0,0,1,3,1,2,150,150,64,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    rows = []
    for start,end,text in intervals:
        # Translation is plain text, so braces do not inject ASS override tags.
        text = text.replace('{','｛').replace('}','｝').replace('\\','＼')
        rows.append(f'Dialogue: 0,{ass_time(start)},{ass_time(end)},Voice,,0,0,0,,{text}')
    Path(path).write_text(header+'\n'.join(rows)+'\n',encoding='utf-8')
