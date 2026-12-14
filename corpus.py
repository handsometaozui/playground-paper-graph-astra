"""Index supplied JATS paragraph IDs without transferring aggregate metadata."""
import hashlib,json,re,unicodedata
from collections import defaultdict,Counter
from pathlib import Path
import xml.etree.ElementTree as ET

def need(test,msg):
    if not test:raise ValueError(msg)

def sha(data):return hashlib.sha256(data).hexdigest()
def norm(s):return ' '.join(str(s).split())
def key(s):return re.sub(r'[\s_\-‐‑–—]+',' ',unicodedata.normalize('NFC',str(s)).casefold()).strip()
def first(d,names):
    return next((d[k] for k in names if k in d and d[k] is not None and d[k]!=''),'')
def val(d,names):
    x=first(d,names)
    return str(x).strip() if isinstance(x,(str,int)) else ''
def doi(x):return re.sub(r'^(?:https?://(?:dx\.)?doi.org/|doi:\s*)','',str(x).strip(),flags=re.I).lower()
SID=['source_id','sourceId','paper_id','document_id','article_id','doc_id','source_key']
PID=['paragraph_id','paragraphId','para_id','jats_id','pid','paragraphId','p_id']
TXT=['text','paragraph_text','content','body_text','plain_text','paragraph','raw_text','sentence']
META={'doi':['doi','DOI','article_doi','source_doi'],'title':['title','article_title','paper_title'],
      'authors':['authors','author','author_list'],'license':['license','licence','license_url','license_name'],
      'source_hash':['source_sha256','source_hash','sha256','xml_sha256','source_file_sha256','sha256_source'],
      'year':['year','publication_year','published'],'version':['version','article_version']}

def metadata(d):
    full={}
    for k in ('source','paper','article','metadata','bibliography','publication'):
        if isinstance(d.get(k),dict):full.update(d[k])
    full.update(d)
    return {k:first(full,names) for k,names in META.items() if first(full,names)!=''}

def walk(x,path='$'):
    if isinstance(x,dict):
        yield path,x
        for k,v in x.items():yield from walk(v,path+'.'+str(k))
    elif isinstance(x,list):
        for i,v in enumerate(x):yield from walk(v,f'{path}[{i}]')

def inspect(inp):
    for p in sorted(inp.rglob('*')):
        if p.is_file() and not p.is_symlink():
            print(p.relative_to(inp),p.stat().st_size)
            if p.suffix.lower()=='.json':
                try:data=json.loads(p.read_text(encoding='utf-8-sig'))
                except ValueError:continue
                print('keys',list(data)[:32] if isinstance(data,dict) else type(data).__name__)
                for path,d in walk(data):
                    if val(d,PID+['id']) and val(d,TXT):
                        print('paragraph candidate',path,list(d)[:25],val(d,TXT)[:110]);break

def section(v):
    if isinstance(v,list):return ' / '.join(map(str,v))
    if isinstance(v,dict):return val(v,['title','name','id'])
    return norm(v)

def read_paras(x,cfg,path='$',sid='',sec='',container=False):
    if isinstance(x,list):
        for i,v in enumerate(x):yield from read_paras(v,cfg,f'{path}[{i}]',sid,sec,container)
    if not isinstance(x,dict):return
    explicit=val(x,[cfg.get('source_field','source_id')]+SID)
    if not explicit and isinstance(x.get('source'),str) and not sid and val(x,PID+['id']):explicit=x['source'].strip()
    if not explicit and isinstance(x.get('source'),dict):explicit=val(x['source'],SID+['id'])
    if explicit:sid=explicit
    sec=section(first(x,['section_path','section_title','section','heading','sec_title','section_name'])) or sec
    if ('paragraphs' in x or 'sections' in x) and 'title' in x and path!='$' and not explicit:
        sec=norm(x['title'])
    pid=val(x,[cfg.get('id_field','paragraph_id')]+PID+(['id'] if container else []))
    text=first(x,[cfg.get('text_field','text')]+TXT)
    if pid and isinstance(text,str) and text.strip():
        yield dict(source_id=sid,paragraph_id=pid,text=text,section=sec,field=path)
        return
    for k,v in x.items():
        if k in ('references','bibliography','metadata','authors','figures_metadata','output_contract'):continue
        para=k.lower() in ('paragraphs','passages','paras','body','blocks','paragraph_index','records','chunks','paragraph_list')
        if para and isinstance(v,dict) and not val(v,PID+['id']):
            for ident,raw in v.items():
                row=raw if isinstance(raw,dict) else {'text':raw}
                yield from read_paras({'paragraph_id':ident,**row},cfg,path+'.'+k+'.'+ident,sid,sec,True)
        else:
            yield from read_paras(v,cfg,path+'.'+k,sid,sec,para or container)

def scan(inp,config):
    files={p.relative_to(inp).as_posix():p for p in sorted(inp.rglob('*')) if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(inp.resolve())}
    hashes={k:sha(p.read_bytes()) for k,p in files.items()}
    docs={}; issues=[]; warnings=[]; unknown=[]; by_key={}; rejected=set()
    def merge(sid,meta,where):
        if not sid:return
        d=docs.setdefault(sid,{'source_id':sid,'metadata_paths':[]})
        d['metadata_paths'].append(where)
        for k,v in meta.items():
            if not v:continue
            if d.get(k) and d[k]!=v:
                if k=='doi' and doi(d[k])!=doi(v):issues.append(f'{sid} DOI mismatch at {where}')
                elif k!='doi':warnings.append(f'{sid} check metadata {k} at {where}')
            else:d[k]=v
    manifests=[f for f in files if Path(f).name=='corpus-manifest.json']
    links={}
    for f in manifests:
        raw=json.loads(files[f].read_text(encoding='utf-8-sig'))
        for path,row in walk(raw):
            sid=val(row,SID+['id'])
            if not sid and re.search(r'\.(sources|papers|documents|articles)\.[^.]+$',path):sid=path.rsplit('.',1)[-1]
            m=metadata(row)
            if not sid or not m:continue
            if not any(k in m for k in ('doi','title','source_hash')):continue
            merge(sid,m,f+':'+path)
            for v in row.values():
                if isinstance(v,str) and v.endswith('.json') and Path(v).name!='material.json':links[Path(v).name]=sid
    for sid,m in config.get('sources',{}).items():
        merge(sid,{k:v for k,v in m.items() if k in META},m.get('locator','explicit configuration'))
    names=['primary-material.json','secondary-material.json','material.json']
    selected=config.get('files') or {f:{} for fname in names for f in files if Path(f).name==fname}
    if not selected:
        selected={f:{} for f in files if f.endswith('.json') and f not in manifests and Path(f).name!='case.json'}
    seen_text=defaultdict(set)
    aggregate=[]
    for f,cfg in selected.items():
        if f not in files:
            issues.append('missing file '+f);continue
        try:
            data=json.loads(files[f].read_text(encoding='utf-8-sig'))
            obj=data
            for k in cfg.get('path',[]):obj=obj[k]
        except (ValueError,IndexError,KeyError,TypeError) as err:
            issues.append(f+' '+str(err));continue
        combined=cfg.get('aggregate',Path(f).name=='material.json')
        m=metadata(data) if isinstance(data,dict) else {}
        rootid=val(data,SID) if isinstance(data,dict) else ''
        same=[sid for sid,d in docs.items() if m.get('doi') and doi(m['doi'])==doi(d.get('doi',''))]
        sid=cfg.get('source_id') or links.get(Path(f).name) or rootid or (same[0] if len(same)==1 else '')
        if combined:
            # A root identifier in an aggregate belongs to the first paper only.
            sid=''
            if isinstance(obj,dict):obj={k:v for k,v in obj.items() if k not in SID+['source']}
        rows=list(read_paras(obj,cfg,'$'+''.join('['+str(k)+']' for k in cfg.get('path',[])),sid,container=True))
        if cfg.get('bind') and sid and not combined:
            for row in rows:row['source_id']=sid
        found={r['source_id'] for r in rows if r['source_id']}
        if not rows:warnings.append(f+' no paragraph ID/text pairs, inspect schema')
        if not combined and len(found)==1:
            only=next(iter(found))
            if sid and only!=sid:issues.append(f+' document source mismatch '+sid+' vs '+only)
            merge(only,m,f+':$')
        for r in rows:
            r['file']=f
            if combined:aggregate.append(r);continue
            if not r['source_id']:unknown.append(f+':'+r['field']);continue
            seen_text[(r['paragraph_id'],norm(r['text']))].add(r['source_id'])
            add(by_key,r,issues,rejected)
    for r in aggregate:
        if not r['source_id']:
            matches=seen_text[(r['paragraph_id'],norm(r['text']))]
            if len(matches)==1:r['source_id']=next(iter(matches))
            else:
                if not matches:unknown.append(r['file']+':'+r['field'])
                else:warnings.append('ambiguous duplicate aggregate '+r['field']+' ignored')
                continue
        add(by_key,r,issues,rejected)
    if unknown:warnings.append(f'{len(unknown)} unassigned paragraphs omitted, first: '+str(unknown[:4]))
    for k in rejected:by_key.pop(k,None)
    for sid,pid in by_key:docs.setdefault(sid,dict(source_id=sid,metadata_paths=[]))
    for sid,d in docs.items():
        d['paragraph_count']=sum(1 for a,b in by_key if a==sid)
        if not d['paragraph_count']:warnings.append(sid+' no mapped paragraphs')
        for k in META:d.setdefault(k,None)
    active=[d for d in docs.values() if d['paragraph_count']]
    for d in active:
        missing=[k for k in ('doi','authors','license','source_hash','title') if not d.get(k)]
        if missing:warnings.append(d['source_id']+' missing metadata: '+','.join(missing))
    for i,d in enumerate(active):
        for e in active[:i]:
            if (d['doi'] and doi(d['doi'])==doi(e['doi'])) or (d['source_hash'] and d['source_hash']==e['source_hash']):
                issues.append('possible duplicate papers '+d['source_id']+' '+e['source_id'])
    return dict(sources=docs,paragraphs=list(by_key.values()),issues=issues,warnings=warnings,files=hashes,config=config)

def add(db,r,issues,rejected):
    k=(r['source_id'],r['paragraph_id'])
    if k in db:
        if norm(r['text'])!=norm(db[k]['text']):
            issues.append('inconsistent paragraph '+str(k)+' at '+r['file']+r['field'])
            rejected.add(k)
        else:db[k]['also_in'].append(r['file']+':'+r['field'])
        return
    r.update(also_in=[],paragraph_sha256=sha(r['text'].encode()))
    db[k]=r

def span(ref,lookup):
    if isinstance(ref,str):
        pair,sep,q=ref.partition('::')
        sid,bar,pid=pair.partition('|')
        need(sep and bar,'use source_id|paragraph_id::exact quote')
        ref={'source_id':sid,'paragraph_id':pid,'quote':q}
    k=str(ref['source_id']),str(ref['paragraph_id'])
    need(k in lookup,'unknown source/paragraph '+str(k))
    r=lookup[k];t=r['text'];q=ref['quote']
    need(isinstance(q,str) and q.strip(),'empty quote')
    starts=[m.start() for m in re.finditer(re.escape(q),t)]
    need(starts,'quote mismatch '+str(k))
    need(len(starts)==1 or 'occurrence' in ref,'ambiguous quote, give occurrence '+str(k))
    n=ref.get('occurrence',1)
    need(isinstance(n,int) and 1<=n<=len(starts),'invalid occurrence')
    start=starts[n-1];end=start+len(q)
    result={k:r[k] for k in ('source_id','paragraph_id','file','field','section','paragraph_sha256')}
    result.update(quote=t[start:end],start=start,end=end,locator=ref.get('locator',''),role=ref.get('role','support'))
    need(result['role'] in ('support','context','method','counter'),'unknown evidence role')
    return result

def xml_check(inp,name,pid):
    p=(inp/name).resolve()
    need(p.is_relative_to(inp.resolve()) and p.suffix.lower()=='.xml','input XML required')
    root=ET.parse(p)
    for el in root.iter():
        if el.get('id')==pid:
            print(ET.tostring(el,encoding='unicode')[:6500]);return
    raise ValueError('No XML element with this ID. Search original text manually, do not invent correspondence.')

def candidates(rows):
    by=defaultdict(dict)
    for r in rows:
        for m in re.finditer(r'\b[A-Z][A-Z0-9-]{1,12}\b|[\u4e00-\u9fff]{2,8}|[A-Za-z][A-Za-z-]{5,}',r['text']):
            word=m[0]
            if word.lower() in ('results','figure','figures','because','through','between','however','including','present','methods','section','reported','therefore','different','using','following'):continue
            by[key(word)].setdefault(r['source_id'],[r['paragraph_id'],word])
    return {k:v for k,v in by.items() if len(v)>1}
