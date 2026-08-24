"""Assemble beat-synced history videos in vertical or long-form format."""
from __future__ import annotations
from pathlib import Path
from utils import get_duration, log, run
SHORT_SIZE=(1080,1920); LONG_SIZE=(1920,1080)

def _short_filter(width:int,height:int)->str:
    return f"split=2[bg][fg];[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},gblur=sigma=28,eq=brightness=-0.16:saturation=0.85[bg2];[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fg2];[fg2]eq=contrast=1.05:saturation=1.05[fg3];[bg2][fg3]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p"

def _long_filter(width:int,height:int,index:int)->str:
    return f"split=2[bg][fg];[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},gblur=sigma=24,eq=brightness=-0.22:saturation=0.72[bg2];[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fg2];[fg2]eq=contrast=1.04:saturation=1.03[fg3];[bg2][fg3]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p"

def _trim_or_loop_to_duration(src:Path,dest:Path,target_duration:float,long_form:bool=False,index:int=0)->None:
    width,height=LONG_SIZE if long_form else SHORT_SIZE;src_duration=get_duration(src);vf=_long_filter(width,height,index) if long_form else _short_filter(width,height);aspect="16:9" if long_form else "9:16"
    if src_duration>=target_duration:cmd=["ffmpeg","-y","-ss",str(0.5 if src_duration>target_duration+0.5 else 0),"-i",str(src),"-t",str(target_duration),"-an","-vf",vf,"-c:v","libx264","-crf","18","-preset","veryfast","-pix_fmt","yuv420p","-r","30","-aspect",aspect,str(dest)]
    else:cmd=["ffmpeg","-y","-stream_loop","-1","-i",str(src),"-t",str(target_duration),"-an","-vf",vf,"-c:v","libx264","-crf","18","-preset","veryfast","-pix_fmt","yuv420p","-r","30","-aspect",aspect,str(dest)]
    run(cmd)

def _mux_beat(video_only:Path,audio:Path,dest:Path)->None:run(["ffmpeg","-y","-i",str(video_only),"-i",str(audio),"-c:v","copy","-c:a","aac","-b:a","192k","-shortest",str(dest)])

def _ass_escape(text:str)->str:
    return text.replace("\\","\\\\").replace("{","\\{").replace("}","\\}")

def _write_ass(beats:list[dict],dest:Path,long_form:bool=False)->None:
    # Previously this wrote a plain .srt and relied on ffmpeg's subtitles filter + force_style
    # to size/position it. In practice ffmpeg's SRT->ASS conversion always uses a fixed internal
    # 384x288 canvas regardless of the real output resolution, and force_style's FontSize/MarginV
    # are interpreted against THAT canvas, not the actual 1080x1920 (or 1920x1080) frame. That
    # made the caption size and position essentially unpredictable (confirmed by direct render
    # tests -- text came out oversized and clipped at the top instead of near the bottom).
    # Writing a real .ass file with PlayResX/PlayResY set to the actual output size removes all
    # of that ambiguity: FontSize/Margin values are then exactly what they say, in real pixels.
    def fmt(t:float)->str:
        h,rem=divmod(t,3600);m,s=divmod(rem,60);cs=int((s-int(s))*100);return f"{int(h)}:{int(m):02d}:{int(s):02d}.{cs:02d}"
    width,height=LONG_SIZE if long_form else SHORT_SIZE
    if long_form:font_size,primary,outline_colour,outline,shadow,margin_l,margin_r,margin_v=36,"&H00F5F5F5","&H00101010",2,1,160,160,50
    else:font_size,primary,outline_colour,outline,shadow,margin_l,margin_r,margin_v=64,"&H00FFFFFF","&H00000000",3,1,90,90,220
    header=(f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nScaledBorderAndShadow: yes\nYCbCr Matrix: None\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,Arial,{font_size},{primary},&H000000FF,{outline_colour},&H00000000,0,0,0,0,100,100,0,0,1,{outline},{shadow},2,{margin_l},{margin_r},{margin_v},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    events=[];t=0.0
    for beat in beats:
        words=beat["line"].split();chunk_size=10 if long_form else 4;chunks=[" ".join(words[j:j+chunk_size]) for j in range(0,len(words),chunk_size)] or [beat["line"]];chunk_duration=beat["duration"]/len(chunks)
        for chunk in chunks:events.append(f"Dialogue: 0,{fmt(t)},{fmt(t+chunk_duration)},Default,,0,0,0,,{_ass_escape(chunk)}");t+=chunk_duration
    dest.write_text(header+"\n".join(events)+"\n",encoding="utf-8")

def assemble(beats:list[dict],footage_paths:list[Path],work_dir:Path,out_path:Path,long_form:bool=False)->Path:
    beat_clips=[]
    for i,(beat,footage) in enumerate(zip(beats,footage_paths)):
        trimmed=work_dir/f"trimmed_{i}.mp4";muxed=work_dir/f"beat_{i}.mp4";_trim_or_loop_to_duration(footage,trimmed,beat["duration"],long_form,i);_mux_beat(trimmed,Path(beat["audio_path"]),muxed);beat_clips.append(muxed)
    concat_list=work_dir/"concat.txt";concat_list.write_text("\n".join(f"file '{c.resolve()}'" for c in beat_clips),encoding="utf-8");concatenated=work_dir/"concatenated.mp4";run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat_list),"-c","copy",str(concatenated)])
    ass_path=work_dir/"captions.ass";_write_ass(beats,ass_path,long_form)
    aspect="16:9" if long_form else "9:16"
    run(["ffmpeg","-y","-i",str(concatenated),"-vf",f"subtitles={ass_path}","-c:v","libx264","-crf","18","-preset","medium","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart","-r","30","-aspect",aspect,str(out_path)])
    duration=get_duration(out_path);log.info("Final %s video written to %s (%.1fs)","long-form" if long_form else "Short",out_path,duration);return out_path

def make_thumbnail(video_path:Path,title:str,dest:Path,thumbnail_text:str|None=None)->Path:
    work=dest.parent;duration=get_duration(video_path);positions=[min(4,duration*0.08),min(duration*0.30,max(8,duration-1)),min(duration*0.58,max(12,duration-1)),min(duration*0.82,max(16,duration-1))];frames=[]
    for i,ss in enumerate(positions):
        p=work/f"thumb_source_{i}.jpg";run(["ffmpeg","-y","-ss",str(ss),"-i",str(video_path),"-frames:v","1","-vf","scale=1600:900:force_original_aspect_ratio=increase,crop=1600:900,eq=contrast=1.18:saturation=1.08,unsharp=5:5:0.5",str(p)]);frames.append(p)
    font="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf";text=(thumbnail_text or "THE UNTOLD STORY").upper().strip()[:36].replace("'","\\'").replace("%","\\%");out_tmp=work/"thumbnail_composite.jpg";fc=(f"[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,eq=contrast=1.18:saturation=1.10,unsharp=5:5:0.5[hero];[1:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,gblur=sigma=24,eq=brightness=-0.28:saturation=0.72[bg1];[2:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,gblur=sigma=24,eq=brightness=-0.32:saturation=0.68[bg2];[3:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,gblur=sigma=24,eq=brightness=-0.35:saturation=0.65[bg3];[bg1][bg2]blend=all_mode=screen:all_opacity=0.20[b12];[b12][bg3]blend=all_mode=screen:all_opacity=0.16[bg];[bg][hero]blend=all_mode=overlay:all_opacity=0.90[base];[base]drawbox=x=0:y=0:w=1280:h=720:color=black@0.14:t=fill,drawbox=x=0:y=450:w=1280:h=270:color=black@0.28:t=fill,drawtext=fontfile={font}:text='{text}':fontcolor=white:fontsize=58:line_spacing=5:borderw=3:bordercolor=black:x=55:y=505[v]");run(["ffmpeg","-y","-i",str(frames[0]),"-i",str(frames[1]),"-i",str(frames[2]),"-i",str(frames[3]),"-filter_complex",fc,"-frames:v","1",str(out_tmp)]);run(["ffmpeg","-y","-i",str(out_tmp),"-vf","scale=1280:720:flags=lanczos","-q:v","2",str(dest)]);return dest
