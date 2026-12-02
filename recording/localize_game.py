"""Install Simplified Chinese art and in-game labels in a staged game."""
import argparse
import configparser
from hashlib import sha256
from pathlib import Path
import re
import shutil

from PIL import Image, ImageDraw, ImageFont


MESSAGES = {
    'This seed is beatable.': ('该种子可以通关。', '#00c000'),
    'This seed is 100%-completable.': ('该种子可以达成全收集。', '#00c000'),
    'This seed is not beatable.': ('该种子无法通关。', '#c00000'),
    'This seed is not 100%-completable.': ('该种子无法达成全收集。', '#c00000'),
    'A keycard is required to operate this door.': ('操作此门需要钥匙卡。', 'white'),
    'The keycard was inserted into the slot.': ('你将钥匙卡插入了卡槽。', 'white'),
    'The keycard was inserted into the slot but nothing happened.': ('你插入了钥匙卡，但没有反应。', 'white'),
    'The door appears to be locked.': ('这扇门似乎锁着。', 'white'),
    'You put on the gas mask.': ('你戴上了防毒面具。', 'white'),
    'You put on the gas mask and you can breathe easier.': ('你戴上了防毒面具，呼吸顺畅多了。', 'white'),
    'You removed the gas mask.': ('你摘下了防毒面具。', 'white'),
    'Double click on this item to take it off.': ('双击此物品即可摘下。', 'white'),
    'Hold Left Shift to run.': ('按住左 Shift 键奔跑。', 'white'),
    'Press Space to blink.': ('按空格键眨眼。', 'white'),
    'Press Spacebar to blink.': ('按空格键眨眼。', 'white'),
    'Press Tab to open the inventory.': ('按 Tab 键打开物品栏。', 'white'),
    'Pick up the paper on the desk.': ('捡起桌上的文件。', 'white'),
    'Double click on the document to view it.': ('双击文件即可查看。', 'white'),
    'You cannot carry any more items.': ('物品栏已满。', 'white'),
    'You pushed the button but nothing happened.': ('你按下按钮，但没有反应。', 'white'),
    'The door will not budge.': ('这扇门打不开。', 'white'),
    'You called the elevator.': ('你呼叫了电梯。', 'white'),
    'You already called the elevator.': ('你已经呼叫了电梯。', 'white'),
    'The elevator is already on this floor.': ('电梯已经在这一层。', 'white'),
    'The elevator appears to be broken.': ('这部电梯似乎坏了。', 'white'),
    'Stop spamming the button.': ('别一直按按钮。', 'white'),
    'Pressing it harder does not make the elevator come faster.': ('再用力按，电梯也不会来得更快。', 'white'),
}
ITEM = re.compile(r'CreateItemTemplate\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"',re.IGNORECASE)


def draw_label(text, color, font, output):
    left,top,right,bottom = font.getbbox(text,stroke_width=2)
    image = Image.new('RGBA',(right-left+6,bottom-top+6))
    ImageDraw.Draw(image).text((3-left,3-top),text,font=font,fill=color,stroke_width=2,stroke_fill='#090909')
    image.save(output)


def install(game, pack, font_path):
    if not (game/'SCP-A1.exe').is_file() or game==pack:
        raise ValueError('Use the private staged SCP-A1 game directory')
    items = {f'item:{kind}':(name,'white') for name, _, kind in
             ITEM.findall((pack/'Items.bb').read_text('utf-8-sig'))}
    if not {'item:key1','item:key2','item:key6','item:gasmask'}<=items.keys():
        raise ValueError('The Simplified Chinese pack is missing its item table')
    items['item:supergasmask'] = ('强化防毒面具','white')
    font = ImageFont.truetype(str(font_path),30)
    output = game/'GFX'/'CB-locale'
    output.mkdir(exist_ok=True)
    index = []
    for key,(text,color) in {**MESSAGES,**items}.items():
        if not key.isascii():
            continue
        filename = sha256(key.encode('ascii')).hexdigest()[:20] + '.png'
        draw_label(text,color,font,output/filename)
        index.extend((key,filename))
    (game/'Data'/'CB-locale.txt').write_text('\n'.join(index)+'\n',encoding='ascii')
    images = 0
    for folder in ('map','items','menu','screens'):
        for source in (pack/'GFX'/folder).iterdir():
            target = game/'GFX'/folder/source.name
            if source.suffix.lower() not in ('.jpg','.png','.bmp') or not target.is_file():
                continue
            if source.read_bytes()!=target.read_bytes():
                shutil.copyfile(source,target)
                images += 1
    subs = pack/'Data'/'subtitles.ini'
    shutil.copyfile(subs,game/'Data'/'subtitles.ini')
    table = configparser.ConfigParser(interpolation=None,strict=False)
    with subs.open(encoding='utf-8-sig') as source:
        table.read_file(source)
    voices = [name.lower() for name in table.sections() if name.lower().endswith('.ogg')]
    (game/'CB-voice-list.txt').write_text('\n'.join(voices)+'\n',encoding='ascii')
    return images, len(index)//2, len(voices)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('game','pack','font'):
        parser.add_argument('--'+flag,required=True,type=lambda value:Path(value).resolve())
    args=parser.parse_args()
    images,labels,voices=install(args.game,args.pack,args.font)
    print(f'Installed {images} new textures, {labels} Chinese labels and {voices} dialogue entries')
