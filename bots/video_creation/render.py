import subprocess
import tempfile
from pathlib import Path


def render(job,clip,out):
    """Use trusted local video only. Silent, burned-in subtitles and portrait output."""
    import textwrap
    if not clip.is_file() or clip.suffix.lower() not in {'.mov','.mp4','.mkv'} or out.suffix.lower()!='.mp4':
        raise ValueError('Choose a local video and a new .mp4 output')
    with tempfile.TemporaryDirectory() as tmp:
        lines=[]
        for i,(start,end,text) in enumerate(job['shots'],1):
            lines.extend([str(i),f'00:00:{start:02},000 --> 00:00:{end:02},000',
                          textwrap.fill(text,32),''])
        Path(tmp,'titles.srt').write_text('\n'.join(lines),encoding='utf-8')
        vf=("scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,subtitles=titles.srt:force_style='FontSize=10,MarginV=35,Outline=1,Alignment=2'")
        subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-n','-stream_loop','-1',
                        '-protocol_whitelist','file','-i',str(clip.resolve()),'-t','20','-an','-vf',vf,
                        '-r','24','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',
                        str(out.resolve())],cwd=tmp,check=True,timeout=300)
