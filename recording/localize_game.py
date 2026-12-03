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
    'You managed to stop the bleeding.': ('你成功止住了血。', 'white'),
    'You took a painkiller, easing the pain slightly.': ('你服下了止痛药，疼痛减轻了一些。', 'white'),
    'You are feeling faint from the amount of blood you have lost.': ('你失血过多，感到一阵眩晕。', 'white'),
    'You do not need to use a first aid kit right now.': ('你现在不需要使用急救包。', 'white'),
}
MESSAGES.update({
    'ui:loading-title': ('设施载入中','white'),
    'ui:loading': ('加载','white'),
    'ui:continue': ('按任意键继续','white'),
    **{f'ending:{key}': (label,'white') for key,label in {
        'title':'游戏结束', 'result':'结局', 'time':'通关用时', 'seed':'地图种子',
        'encountered':'遭遇的 SCP', 'unlocked':'解锁的成就', 'rooms':'探索的房间',
        'documents':'发现的文件', 'refined':'914 加工的物品',
        'achievements':'成就', 'menu':'主菜单',
    }.items()},
    'Press Left Shift to run.': ('按左 Shift 键疾跑。','white'),
    'You bandaged the wounds and took a painkiller. You feel fine.': ('你包扎了伤口，服了止痛药。感觉好多了。','white'),
    'You bandaged the wounds and took a painkiller, but you were not able to stop the bleeding.': ('你包扎了伤口，服了止痛药，但出血仍未止住。','white'),
    'You bandaged the wounds and took a painkiller, but you still feel sore.': ('你包扎了伤口，服了止痛药，伤口还在疼。','white'),
    'You took a painkiller, but it still hurts to walk.': ('你服了止痛药，走路时仍觉得疼。','white'),
    'The wounds were way too severe to staunch the bleeding completely.': ('伤口太严重，无法完全止血。','white'),
    'You bandaged the wounds but were unable to staunch the bleeding completely.': ('你包扎了伤口，但无法完全止血。','white'),
    **{f'A keycard with security clearance {level} or higher is required to operate this door.':
       (f'这扇门需要{level}级或更高等级的门卡。','white') for level in range(1,6)},
})
ITEM = re.compile(r'CreateItemTemplate\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"',re.IGNORECASE)


def draw_label(text, color, font, output):
    left,top,right,bottom = font.getbbox(text,stroke_width=2)
    image = Image.new('RGBA',(right-left+6,bottom-top+6))
    ImageDraw.Draw(image).text((3-left,3-top),text,font=font,fill=color,stroke_width=2,stroke_fill='#090909')
    image.save(output)


def install(game, pack, font_path, *, ui_only=False):
    if not (game/'SCP-A1.exe').is_file() or game==pack:
        raise ValueError('Use the private staged SCP-A1 game directory')
    items = {f'item:{kind}':(name,'white') for name, _, kind in
             ITEM.findall((pack/'Items.bb').read_text('utf-8-sig'))}
    if not {'item:key1','item:key2','item:key6','item:gasmask'}<=items.keys():
        raise ValueError('The Simplified Chinese pack is missing its item table')
    items['item:supergasmask'] = ('强化防毒面具','white')
    items['item:finefirstaid'] = ('小急救包','white')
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
    for folder in (() if ui_only else ('map','items','menu','screens')):
        localized = pack/'GFX'/folder
        for source in localized.rglob('*'):
            target = game/'GFX'/folder/source.relative_to(localized)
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
    parser.add_argument('--ui-only', action='store_true', help='Update text and dialogue without modifying textures')
    args=parser.parse_args()
    images,labels,voices=install(args.game,args.pack,args.font,ui_only=args.ui_only)
    print(f'Installed {images} new textures, {labels} Chinese labels and {voices} dialogue entries')
