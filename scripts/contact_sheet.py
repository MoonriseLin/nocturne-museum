"""Compose a catalogue plate from the museum's 21 rendered object portraits."""
import shutil
import json
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'web' / 'assets'

def font(family, size):
    path = subprocess.check_output(['fc-match', '-f', '%{file}', family], text=True)
    return ImageFont.truetype(path, size)

def main():
    rooms=json.loads((ASSETS/'museum.json').read_text())['rooms']
    paper='#132022'; white='#edeae1'; brass='#dac296'; muted='#adbcb7'
    width, margin, gutter, card = 1944, 48, 10, 254
    image=Image.new('RGB',(width,1206),paper)
    d=ImageDraw.Draw(image)
    title=font('Noto Serif CJK SC',49)
    hall=font('Noto Serif CJK SC',30)
    name=font('Noto Serif CJK SC',22)
    mono=font('DejaVu Sans Mono',15)
    small=font('Noto Sans CJK SC',18)
    d.text((margin,22),'夜航藏室  /  全馆藏品',font=title,fill=white)
    d.text((width-margin,50),'NOCTURNE COLLECTION   /   GROUP 25',font=mono,fill=brass,anchor='rm')
    for row,room in enumerate(rooms):
        y=108+row*346
        d.line((margin,y,width-margin,y),fill='#496060',width=1)
        d.text((margin,y+20),room['name'],font=hall,fill=white)
        d.text((margin+120,y+45),room['en'].upper(),font=mono,fill=muted,anchor='lm')
        d.text((width-margin,y+45),f"0{row+1}   /   03",font=mono,fill=muted,anchor='rm')
        for i,e in enumerate(room['exhibits']):
            x=margin+i*(card+gutter); top=y+76
            photo=Image.open(ASSETS/(e['model']+'-object.jpg')).convert('RGB')
            photo.thumbnail((card,192),Image.Resampling.LANCZOS)
            image.paste(photo,(x,top))
            d.text((x,top+201),e['id'],font=mono,fill=brass)
            d.text((x,top+220),e['title'],font=name,fill=white)
    d.line((margin,1152,width-margin,1152),fill='#496060')
    d.text((margin,1158),'三座展厅  /  二十一件原创三维展品',font=small,fill=muted)
    image.save(ASSETS/'collection.jpg',quality=94,subsampling=0)
    shutil.copyfile(ASSETS/'collection.jpg',ROOT/'21件藏品一览.jpg')

if __name__=='__main__':
    main()
