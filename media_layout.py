import re, os
from pathlib import Path


MEDIA_ROOTS = tuple(Path('/media') / name for name in (
    'classic','retro_hd','retro_new','retrotv','serien','retrotv_extra','serien2','retrotv_netac'))

MEDIA_EXTENSIONS = {'.mp4','.mkv','.avi','.mov','.m4v','.mpg','.mpeg','.wmv','.ts','.webm'}

MEDIA_SKIP = {'werbung','advertising','commercials','lost+found','$recycle.bin','special','specials','f1 rennen'}

MEDIA_GENERIC = {'filme','filme_classic','movies','media','retrotv','1_morgens','2_nachmittag','3_abends','4_nachts'}

MEDIA_EP = re.compile(r'(?i)\bS(\d{1,3})[ ._\-]*E(\d{1,3})\b')

MEDIA_SEASON = re.compile(r'(?i)^(?:season|staffel)[ ._\-]*(\d{1,3})$')

def media_sort(value):
    return str(value).casefold()

def media_record(path, root, size):
    rel=path.relative_to(root); parts=rel.parts[:-1]; low=[p.casefold() for p in parts]
    if any(p in MEDIA_SKIP or p.startswith('.') for p in low): return None
    title=path.stem.replace('_',' '); ep=MEDIA_EP.search(title)
    series=''; season=None; episode=None; collection=''
    for i,part in enumerate(parts):
        match=MEDIA_SEASON.fullmatch(part)
        if match and i>0:
            series=parts[i-1]; season=int(match[1]); break
    if not series:
        for i,part in enumerate(low):
            if part in ('serien','series','tv shows') and i+1<len(parts):
                series=parts[i+1]; break
    if ep:
        season=int(ep[1]); episode=int(ep[2]);
        if not series: series=title[:ep.start()].strip(' .-') or 'Unbekannte Serie'
    if not series:
        parents=[p for p in parts if p.casefold() not in MEDIA_GENERIC]
        if parents: collection=parents[-1]
        if re.search(r'(?i)\bjohn[ .-]+wick\b',title): collection='John Wick'
        elif re.search(r'(?i)planet der affen',title): collection='Planet der Affen'
    # Match the local naming convention; a year in a title is only a hint.
    years=re.findall(r'(?<!\d)(?:19\d{2}|20\d{2})(?!\d)',title)
    return {'path':str(path),'title':title,'series':series,'season':season,'episode':episode,
            'collection':collection,'size':size,'year':years[-1] if years and not series else ''}

def media_scan(roots=MEDIA_ROOTS, require_mount=True):
    rows=[]; active=0; seen=set(); errors=[]
    for root in roots:
        root=Path(root)
        if not root.is_dir() or (require_mount and not root.is_mount()): continue
        active+=1
        for folder,dirs,files in os.walk(root,followlinks=False,onerror=lambda e: errors.append(str(e))):
            dirs[:]=[d for d in dirs if not d.startswith('.') and d.casefold() not in MEDIA_SKIP
                     and not (Path(folder)/d).is_symlink()]
            for name in files:
                path=Path(folder)/name
                if path.suffix.casefold() not in MEDIA_EXTENSIONS or path.is_symlink(): continue
                try:
                    st=path.stat()
                    if not path.is_file() or st.st_size<=0 or (st.st_dev,st.st_ino) in seen: continue
                    row=media_record(path,root,st.st_size)
                    if row:
                        seen.add((st.st_dev,st.st_ino)); rows.append(row)
                except OSError as e: errors.append(str(e))
    rows.sort(key=lambda r:(media_sort(r['title']),r['path']))
    return rows,active,len(errors)

def cover_movie_query(name,year):
    title=re.sub(r'^\s*\d{1,2}\.\s+','',name).strip()
    if year:
        title=re.sub(r'\s*[-–._ ]*\(?'+re.escape(year)+r'\)?\s*$','',title).strip(' -._')
    return title
