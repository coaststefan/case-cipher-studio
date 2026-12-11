"""No paid assets or services. Pillow frames and FFmpeg H.264/AAC video."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from PIL import Image, ImageDraw, ImageFont
from puzzles import validate

GREEN='#101f1b'; PAPER='#f4ecd9'; GOLD='#d3b77a'; MUTED='#b8c6bb'
def font(size, bold=False, mono=False):
    candidates=[os.environ.get('CASE_CIPHER_FONT',''),f'C:/Windows/Fonts/{"consola" if mono else "arialbd" if bold else "arial"}.ttf',f'/usr/share/fonts/truetype/dejavu/DejaVuSans{"Mono" if mono else "-Bold" if bold else ""}.ttf']
    for path in candidates:
        if path and Path(path).exists(): return ImageFont.truetype(path,size)
    raise RuntimeError('A readable TrueType font is required')

def lines(draw, text, x, y, size=42, width=840, fill=PAPER, bold=False, gap=12):
    f=font(size,bold); row=''
    for word in text.split():
        trial=(row+' '+word).strip()
        if draw.textlength(trial,font=f)>width:
            if not row: raise ValueError('Unbreakable text is too wide')
            draw.text((x,y),row,font=f,fill=fill); y+=size+gap; row=word
        else: row=trial
    draw.text((x,y),row,font=f,fill=fill)
    return y+size+gap

def frame(p, stage):
    im=Image.new('RGB',(1080,1920),GREEN); d=ImageDraw.Draw(im)
    for x in range(60,1020,60): d.line((x,120,x,1620),fill='#172a23')
    d.rectangle((72,140,1008,151),fill=GOLD)
    d.text((90,185),'CASE CIPHER / STUDIO',font=font(31,True),fill=GOLD)
    d.text((90,245),p['id'],font=font(25,mono=True),fill=MUTED)
    title={'wordsearch':'RECOVER THE CLUE','cipher':'CRACK THE MESSAGE','deduction':'MATCH THE BADGE'}[p['kind']]
    y=lines(d,title,90,320,66,820,bold=True)
    y=lines(d,f"The {p['place']} file",90,y+16,36,fill=GOLD)
    reveal=stage=='answer'
    d.text((90,555),'SOLUTION' if reveal else 'YOUR EVIDENCE',font=font(29,True),fill=GOLD)
    if p['kind']=='wordsearch':
        d.text((90,620),'Find '+p['word'],font=font(43,True),fill=PAPER)
        d.text((90,687),'Any straight direction. No wrapping.',font=font(30),fill=MUTED)
        step=84; left=105; top=790
        for r,row in enumerate(p['grid']):
            for c,ch in enumerate(row):
                x=left+c*step;y=top+r*step
                found=reveal and [r,c] in p['path']
                d.rounded_rectangle((x,y,x+75,y+75),radius=7,fill=GOLD if found else '#20372d')
                d.text((x+23,y+13),ch,font=font(44,mono=True),fill=GREEN if found else PAPER)
        if reveal: lines(d,p['answer'],90,1585,30,width=850,fill=GOLD)
    elif p['kind']=='cipher':
        y=lines(d,f'Each letter was shifted forward {p["shift"]} places in A-Z. Wrap after Z. Move backward to decode.',90,630,40)
        d.rounded_rectangle((90,y+30,930,y+300),radius=20,fill='#20372d')
        lines(d,p['encoded'],125,y+70,58,width=760,fill=GOLD,bold=True)
        if reveal:
            y=lines(d,p['answer'],90,y+385,56,bold=True)
            lines(d,f'Undo the +{p["shift"]} shift on every letter; spaces stay unchanged.',90,y+25,38,fill=MUTED)
        else: lines(d,'What does the note say?',90,y+385,48,bold=True)
    else:
        y=lines(d,'A lost badge has BOTH features below. Which person owns it?',90,625,40)
        d.text((90,y+25),' + '.join(p['clues']).upper(),font=font(48,True),fill=GOLD)
        y+=130
        for name,color,symbol in p['suspects']:
            hit=reveal and name==p['answer']
            d.rounded_rectangle((90,y,930,y+115),radius=12,fill=GOLD if hit else '#20372d')
            d.text((115,y+22),f'{name}: {color} / {symbol}',font=font(42),fill=GREEN if hit else PAPER);y+=140
        if reveal: lines(d,f'{p["answer"]} is the only match for both clues.',90,y+20,42,fill=GOLD)
    d.rectangle((90,1740,930,1743),fill=GOLD)
    d.text((90,1780),'CASE CLOSED / PLAY MORE' if reveal else 'PAUSE TO SOLVE / ANSWER FOLLOWS',font=font(28,True),fill=GOLD)
    d.text((90,1830),'casecipherstudio.com',font=font(32),fill=PAPER)
    return im

def render(p, folder, video=True):
    validate(p); folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    for stage in ('challenge','answer'): frame(p,stage).save(folder/f'{stage}.png')
    (folder/'puzzle.json').write_text(json.dumps(p,indent=2),encoding='utf-8')
    if video:
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg: raise RuntimeError('FFmpeg is required')
        # Twenty seconds of fair solving time, ten seconds of complete solution.
        cmd=[ffmpeg,'-hide_banner','-loglevel','error','-y','-loop','1','-i',str(folder/'challenge.png'),'-loop','1','-i',str(folder/'answer.png'),'-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-filter_complex',"[0:v]trim=duration=20,setpts=PTS-STARTPTS,fps=24[a];[1:v]trim=duration=10,setpts=PTS-STARTPTS,fps=24[b];[a][b]concat=n=2:v=1:a=0,drawbox=x=90:y=1710:w=840:h=8:color=0x20372d:t=fill,drawbox=x=90:y=1710:w=840:h=8:color=0xd3b77a:t=fill:enable='gte(t,20)'[v]",'-map','[v]','-map','2:a','-t','30','-c:v','libx264','-preset','ultrafast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','96k','-movflags','+faststart',str(folder/'video.mp4')]
        subprocess.run(cmd,check=True,timeout=180)
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(folder/'video.mp4')]))
        v=next(s for s in probe['streams'] if s['codec_type']=='video')
        assert (v['width'],v['height'],v['codec_name'])==(1080,1920,'h264')
        assert 29.9<=float(probe['format']['duration'])<=30.2
        assert any(s['codec_type']=='audio' and s['codec_name']=='aac' for s in probe['streams'])
        (folder/'validation.json').write_text(json.dumps({'puzzle_valid':True,'width':1080,'height':1920,'duration':30,'codec':'h264/aac'}),encoding='utf-8')
    return folder
