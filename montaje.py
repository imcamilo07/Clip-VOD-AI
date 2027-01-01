"""Encuadre por caras frontales y títulos locales con libass."""
from pathlib import Path
import math
import os
import subprocess
import tempfile


def auto_crop(source, start, end):
    import cv2
    detector=cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
    cap=cv2.VideoCapture(str(source))
    centers=[]
    try:
        for i in range(min(24,max(1,math.ceil(end-start)))):
            t=i*(end-start)/min(24,max(1,math.ceil(end-start)))
            cap.set(cv2.CAP_PROP_POS_MSEC,(start+t)*1000)
            ok,frame=cap.read()
            if not ok:
                return None
            h,w=frame.shape[:2]
            if w/h<=9/16:
                return None
            thumb=cv2.resize(frame,(320,max(1,round(320*h/w))))
            faces=detector.detectMultiScale(cv2.cvtColor(thumb,cv2.COLOR_BGR2GRAY),1.1,4,minSize=(18,18))
            if len(faces)!=1:
                return None
            x,_,fw,_=faces[0]
            centers.append((t,(x+fw/2)/320))
    finally:
        cap.release()
    expr=f"{centers[-1][1]:.4f}"
    for (a,x),(b,y) in reversed(list(zip(centers,centers[1:]))):
        expr=f"if(lt(t,{b:.5f}),{x:.4f}+({y-x:.4f})*(t-{a:.5f})/{b-a:.5f},{expr})"
    return expr


def stamp(seconds):
    ticks=round(seconds*100)
    return f"{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}"


def safe_line(text):
    return " ".join(text.split()).replace("\\","＼").replace("{","｛").replace("}","｝")


def render(source,target,start,end,mode,width,title,cues):
    if mode not in ("original","grupo","auto","centro","izquierda","derecha") or width not in (720,1080):
        raise ValueError("Formato no válido")
    height=width*16//9
    x={"centro":".5","izquierda":"0","derecha":"1"}.get(mode)
    if mode=="auto":
        try:
            x=auto_crop(source,start,end)
        except ImportError as exc:
            raise ValueError("El seguimiento necesita opencv-python-headless") from exc
    if x is not None:
        vf=f"crop=w='min(iw,trunc(ih*9/32)*2)':h='min(ih,trunc(iw*16/18)*2)':x='max(0,min(iw-ow,iw*({x})-ow/2))':y=(ih-oh)/2,scale={width}:{height},setsar=1"
    elif mode!="original":
        vf=f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    else:
        vf="scale=trunc(iw/2)*2:trunc(ih/2)*2"
    lines=["[Script Info]","ScriptType: v4.00+","PlayResX: 720","PlayResY: 1280","[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"]
    for style,alignment in [("Top",8),("Sub",2)]:
        lines.append(f"Style: {style},DejaVu Sans,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,{alignment},35,35,70,1")
    lines.extend(["[Events]","Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"])
    for a,b,style,text in [(0,end-start,"Top",title)]+[(a-start,b-start,"Sub",text) for a,b,text in cues]:
        a,b=max(0,a),min(end-start,b)
        if b>a and text.strip():
            lines.append(f"Dialogue: 0,{stamp(a)},{stamp(b)},{style},,0,0,0,,{safe_line(text)}")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        temp=Path(tmp).resolve()
        if title or cues:
            (temp/"overlay.ass").write_text("\n".join(lines)+"\n")
            vf+=",ass=overlay.ass"
        subprocess.run(["ffmpeg","-v","error","-nostdin","-ss",str(start),"-i",str(source.resolve()),
                        "-t",str(end-start),"-map","0:v:0","-map","0:a:0?","-vf",vf,
                        "-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast","-c:a","aac","-movflags","+faststart","preview.mp4"],
                       cwd=temp,check=True)
        os.link(temp/"preview.mp4",target)
