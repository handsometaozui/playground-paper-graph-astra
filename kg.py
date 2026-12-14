"""Paper Graph. Use python kg.py --help. Python 3.10+, standard library."""
from pathlib import Path
import sys,json,re,argparse,io,csv
from collections import Counter
import xml.etree.ElementTree as ET
from contract import load,save,dump,spec,schema_issues,expand
from corpus import sha,need,scan,inspect,xml_check,candidates,span,norm
from graph import validate,execute,canon,fingerprint,TYPES,REL

def unique(items):
    d={}
    for k,v in items:
        need(k not in d,'duplicate JSON key '+k)
        d[k]=v
    return d

def parse(text):return json.loads(text,object_pairs_hook=unique,parse_constant=lambda s:need(False,'nonfinite value'))

def line(r):
    return f"{r['source_id']}|{r['paragraph_id']} [{r['section']}] {r['text']}"

def search(a,corpus):
    rows=corpus['paragraphs']
    chosen=set()
    for i,r in enumerate(rows):
        if a.source and r['source_id']!=a.source:continue
        if a.ids and r['paragraph_id'] not in a.ids:continue
        if a.section and not re.search(a.section,r['section'],re.I):continue
        if a.query and not re.search(a.query,r['text'],re.I):continue
        for j in range(max(0,i-a.around),min(len(rows),i+a.around+1)):
            if rows[j]['source_id']==r['source_id']:chosen.add(j)
    for i in sorted(chosen)[a.start:a.start+a.limit]:print(line(rows[i])[:a.width or None])
    print('matches with context',len(chosen))

def fresh(case):
    return dict(case_id=case.get('case_id',case.get('id')),contract=case.get('output_contract',{}),
                nodes={},edges={},decisions={},queries={},gaps={},changes=[],fields={},coverage={},
                limits=[],status='partial',reason='Building graph')

def initialize(a):
    need(not state_path.exists() or a.reset or a.extend,'project exists, use find or put. --reset clears state')
    case=load(inp/'case.json',{})
    s=fresh(case)
    if not a.extend:
        save(out/'result.json',{**spec(s['contract']),'case_id':s['case_id'],'status':'partial','reason':'Reading corpus'})
    cfg=load(Path(a.config)) if a.config else {}
    c=scan(inp,cfg)
    if a.extend:
        old=load(work/'corpus.json')
        prior=load(state_path)
        need(prior and old and prior['case_id']==s['case_id'] and prior['contract']==s['contract'],'case or contract changed')
        by={(r['source_id'],r['paragraph_id']):r['text'] for r in c['paragraphs']}
        need(not c['issues'] and all(by.get((r['source_id'],r['paragraph_id']))==r['text'] for r in old['paragraphs']),
             'existing paragraphs changed or missing, retain old project and audit changes separately')
        for sid,d in old['sources'].items():
            need(sid in c['sources'] and all(c['sources'][sid].get(k)==d[k] for k in ('doi','source_hash') if d.get(k)),'existing DOI or version changed')
        s=prior
        s.update(status='partial',reason='Review added sources')
        s['changes'].append(dict(revision=len(s['changes'])+1,added_sources=sorted(set(c['sources'])-set(old['sources'])),message='Corpus extended, identifiers preserved'))
    print('case',s['case_id'],'contract',dump(s['contract'])[:2400])
    save(work/'corpus.json',c)
    save(work/'paragraphs.txt','\n'.join(line(r) for r in c['paragraphs'])+'\n')
    save(work/'fields.json',spec(s['contract']))
    pairs=candidates(c['paragraphs'])
    save(work/'candidates.json',pairs)
    for sid,d in c['sources'].items():
        print(sid,d['paragraph_count'],d['doi'],str(d['title'])[:130])
        rows=[r for r in c['paragraphs'] if r['source_id']==sid]
        print('sections',list(Counter(r['section'] for r in rows).items())[:30])
        if rows:print(line(rows[0])[:300])
    print('shared lexical candidates, not identities:',list(pairs)[:25])
    s['corpus_hash']=fingerprint(c)
    save(state_path,s)
    render(s,c,True)

def amend(s,b):
    groups=('nodes','edges','decisions','queries','gaps')
    allowed=set(groups)|{'remove','fields','coverage','limits','status','reason','change'}
    need(isinstance(b,dict) and set(b)<=allowed,'unknown keys, expected '+str(sorted(allowed)))
    delta={}
    for name,keys in b.get('remove',{}).items():
        need(name in groups and isinstance(keys,list),'remove needs group → IDs')
        for k in keys:
            need(k in s[name],'unknown ID '+k)
            s[name].pop(k)
    for name in groups:
        seen=set()
        for item in b.get(name,[]):
            k=item['id']
            need(isinstance(k,str) and re.fullmatch(r'[\w.-]+',k) and k not in seen,'duplicate or invalid ID '+str(k))
            seen.add(k)
            old=s[name].get(k)
            if old!=item:
                delta.setdefault(name,[]).append(dict(id=k,before=fingerprint(old) if old else None,after=fingerprint(item)))
                s[name][k]=item
    need(not set(s['nodes']) & set(s['edges']),'node and edge IDs must be disjoint')
    if 'limits' in b:
        need(isinstance(b['limits'],list) and all(isinstance(i,str) for i in b['limits']),'limits must be string list')
        s['limits']=b['limits']
    for k in ('fields','coverage'):s[k].update(b.get(k,{}))
    s['status']=b.get('status','partial')
    need(s['status'] in ('partial','success','unable','refused'),'invalid status')
    s['reason']=b.get('reason','' if s['status']=='success' else 'In progress')
    s['changes'].append(dict(revision=len(s['changes'])+1,message=b.get('change',''),updates=delta,
                         removed=b.get('remove',{}),fields=list(b.get('fields',{}))))

def graphml(nodes,edges):
    ns='http://graphml.graphdrawing.org/xmlns'
    root=ET.Element('graphml',xmlns=ns)
    attrs=['label','kind','sources','record']
    for k in attrs:ET.SubElement(root,'key',{'id':k,'for':'all','attr.name':k,'attr.type':'string'})
    g=ET.SubElement(root,'graph',id='research',edgedefault='directed')
    for objs,tag in [(nodes,'node'),(edges,'edge')]:
        for v in objs:
            item=ET.SubElement(g,tag,{k:v[k] for k in (['id'] if tag=='node' else ['id','source','target'])})
            values=[v.get('label',v.get('relation')),v.get('type',v.get('strength')),','.join(v['source_ids']) if tag=='node' else v['source_id'],canon(v)]
            for k,t in zip(attrs,values):ET.SubElement(item,'data',key=k).text=t
    return ET.tostring(root,encoding='unicode')+'\n'

def csvtext(rows,cols):
    stream=io.StringIO()
    w=csv.writer(stream,lineterminator='\n')
    w.writerow(cols)
    for r in rows:
        values=[r.get(k,'') for k in cols]
        w.writerow([("'"+v if v.lstrip().startswith(('=','+','-','@')) else v) if isinstance(v,str) else canon(v) for v in values])
    return stream.getvalue()

def present(graph,queries,limits):
    nodes={n['id']:n for n in graph['nodes']}
    edges={e['id']:e for e in graph['edges']}
    text=[f"# {graph['case_id']} · Paper Graph",f"{len(nodes)} nodes · {len(edges)} directed edges · {len(queries)} queries"]
    for d in graph['sources']:
        text.append(f"- {d['source_id']} · {d.get('title')} · {d.get('doi')} · {d['paragraph_count']} paragraphs")
    text+=['## Alignment']+[f"- {i['action']} {' / '.join(i['nodes'])} · {i['reason']}" for i in graph['alignments']]
    for q in queries:
        text.extend(['## '+q['id']+' · '+q['question'],q['status']+' · '+q['reason'],canon(q['selector'])])
        for item in q.get('context_only',[]):text.append('Context only · '+item['id']+' '+item['relation']+' · '+item['evidence'][0]['quote'])
        for ev in q.get('candidate_evidence',[]):text.append('Candidate '+ev['owner']+' · '+ev['source_id']+'|'+ev['paragraph_id']+' · '+ev['quote'])
        for path in q['paths']:text.append(' ↝ '.join(nodes[n]['label'] for n in path['nodes']))
        for sid,ids in q['groups'].items():
            text.append('### '+sid)
            for i in ids:
                e=edges[i]
                text.append(f"**{i}** {nodes[e['source']]['label']} → {e['relation']} → {nodes[e['target']]['label']}  \n"
                     +f"{e['condition']} · {e['strength']} · {e['polarity']} · {e['why']}")
                if e.get('uncertainty'):text.append('? '+e['uncertainty'])
                for v in e['evidence']:text.append(f"> {v['quote']}\n\n{sid} · {v['paragraph_id']} · {v['section']} · {v['role']}")
    text+=['## Limits']+limits
    return '\n\n'.join(text)+'\n'

def render(s,c,write):
    nodes,edges,identity,a=validate(s,c)
    errors=a['errors'];pending=a['pending'];warnings=a['warnings']
    errors.extend(c['issues']);warnings.extend(c['warnings'])
    changed=[f for f,h in c['files'].items() if not (inp/f).is_file() or sha((inp/f).read_bytes())!=h]
    if changed or fingerprint(c)!=s['corpus_hash']:
        errors.append('input or index changed '+str(changed));nodes={};edges={};identity=[]
    nlist=list(nodes.values());elist=list(edges.values());docs=list(c['sources'].values())
    active={d['source_id'] for d in docs if d['paragraph_count']}
    if len(active)<2:errors.append('need two independently identified sources')
    counts={}
    for sid in sorted(active):
        nn=sum(sid in n['source_ids'] for n in nlist);ne=sum(sid==e['source_id'] for e in elist)
        counts[sid]={'nodes':nn,'edges':ne}
        if not nn or not ne:errors.append(sid+' missing grounded nodes or edges')
    if not any(x['action'] in ('merge','separate','unresolved','related') and
               len({v['source_id'] for v in x['evidence']})>1 for x in identity):
        warnings.append('no explicit cross-paper identity review')
        if not s['limits']:pending.append('record cross-source alignment or explain why there is no candidate in limits')
    for g in s['gaps'].values():
        if not all(g.get(k) for k in ['item','scope','reason']):errors.append(g['id']+' needs item, scope, reason')
    query_results=[];selectors=set();hit=set()
    for q in s['queries'].values():
        try:
            need(q.get('question'),'missing question')
            answer=execute(q,nodes,edges)
            selectors.add(canon({k:v for k,v in q.items() if k not in ('id','question','limit')}))
            query_results.append(answer)
            if answer['edges']:hit.add(tuple(sorted(answer['edges'])))
            if answer['truncated']:warnings.append(q['id']+' truncated, refine selector')
        except (ValueError,TypeError,KeyError,AttributeError) as ex:errors.append(q['id']+' '+str(ex))
    if len(selectors)<3:errors.append('execute at least 3 distinct query selectors')
    if len(hit)<3:warnings.append('add diverse evidence-bearing queries if possible')
    if not hit:errors.append('no query retrieved edges')
    if any(q['status']=='ambiguous' for q in query_results):warnings.append('ambiguous selectors require qualified IDs or explicit disclosure')
    if not any(r['status'] in ('unknown','ambiguous','incomplete','qualified') for r in query_results) and not s['gaps']:
        warnings.append('review unsupported or unknown relations')
    for task,refs in s['coverage'].items():
        if isinstance(refs,list):
            for item in refs:
                if item not in nodes and item not in edges and item not in s['queries'] and item not in s['gaps']:errors.append('broken coverage link '+str(item))
    evidence=[dict(owner=obj['id'],**ref) for obj in nlist+elist for ref in obj['evidence']]
    gaps=list(s['gaps'].values())
    limits=s['limits']+[g.get('item','')+' · '+g.get('reason','') for g in gaps]+[i['id']+' '+i['reason'] for i in query_results if i['status'] in ('unknown','ambiguous','incomplete')]+pending
    limits+=[e['id']+' '+e['uncertainty'] for e in elist if e.get('uncertainty')]
    graph=dict(case_id=s['case_id'],nodes=nlist,edges=elist,sources=docs,alignments=identity,coverage=s['coverage'],gaps=gaps)
    pieces={'graph.json':dump(graph)+'\n','queries.json':dump(query_results)+'\n','graph.graphml':graphml(nlist,elist),
          'nodes.csv':csvtext(nlist,['id','label','type','level','aliases','source_ids','strength','evidence']),
          'edges.csv':csvtext(elist,['id','source','relation','target','source_id','condition','metric','value','unit','polarity','strength','why','uncertainty','evidence']),
          'report.md':present(graph,query_results,limits)}
    schema=s['contract']; fields=spec(schema)
    lib=dict(graph=graph,knowledge_graph=graph,nodes=nlist,entities=nlist,edges=elist,relations=elist,relationships=elist,
        sources=docs,evidence=evidence,alignments=identity,entity_alignment=identity,queries=query_results,query_results=query_results,
        gaps=gaps,coverage=s['coverage'],changes=s['changes'],uncertainty=limits,main_result=dict(graph=graph,queries=query_results))
    for group in [nlist,elist,query_results]:
        for obj in group:lib['item.'+obj['id']]=obj
    fields.update({k:lib[k] for k in fields if k in lib})
    fields.update(expand(s['fields'],lib))
    result=dict(main_result=lib['main_result'],evidence=evidence,sources=docs,uncertainty=limits,changes=s['changes'],artifacts=list(pieces)+['audit.json'])
    result.update(fields)
    result.update(case_id=s['case_id'],status=s['fields'].get('status',s['status']),reason=s['fields'].get('reason',s['reason']))
    if isinstance(schema,dict) and 'properties' in schema and schema.get('additionalProperties') is False:
        result={k:v for k,v in result.items() if k in schema['properties'] or k=='case_id'}
    if not write:
        result=load(out/'result.json',{})
        if result!=load(work/'snapshot.json'):warnings.append('manual edits, inspect final contract and evidence')
        for name,text in pieces.items():
            if not (out/name).exists() or (out/name).read_text(encoding='utf8')!=text:errors.append('changed output '+name)
        if not (out/'audit.json').exists():errors.append('missing audit')
    if result.get('case_id')!=s['case_id'] or s['case_id'] is None:errors.append('case_id missing or changed')
    for k in spec(schema):
        if k not in result or result[k] is None:errors.append('unfilled contract field '+k)
    if isinstance(schema,dict) and 'properties' in schema:errors.extend(schema_issues(result,schema))
    status=s['status']
    if (pending or errors) and status=='success':status='partial'
    if status!='success' and (status!=s['status'] or result.get('status') in ('success','成功')):
        if 'status' in result:result['status']=status
        if 'reason' in result:result['reason']=' | '.join((errors+pending)[:5]) or s['reason']
    a.update(status=status,by_source=counts,nodes=len(nlist),edges=len(elist),queries=len(query_results),evidence=len(evidence),
             graph_sha256=sha(pieces['graph.json'].encode()),files=c['files'],result_keys=list(result),changes=s['changes'])
    if write:
        for name,text in pieces.items():save(out/name,text)
        save(out/'audit.json',a)
        save(out/'result.json',result)
        save(work/'snapshot.json',result)
    print(status,counts,'queries',[(q['id'],q['status'],len(q['edges'])) for q in query_results])
    print('errors',len(errors),'pending',len(pending),'warnings',len(warnings))
    print('\n'.join((errors+pending+warnings)[:20]))
    return a

def main():
    global inp,work,out,state_path
    cli=argparse.ArgumentParser()
    cli.add_argument('--base',type=Path)
    cmds=cli.add_subparsers(dest='cmd',required=True)
    for k in ('inspect','schema','check'):cmds.add_parser(k)
    q=cmds.add_parser('scan')
    q.add_argument('--config')
    g=q.add_mutually_exclusive_group()
    g.add_argument('--reset',action='store_true');g.add_argument('--extend',action='store_true')
    q=cmds.add_parser('find')
    q.add_argument('query',nargs='?',default='');q.add_argument('--source');q.add_argument('--section')
    q.add_argument('--ids',nargs='+')
    for k,n in [('limit',12),('width',0),('start',0),('around',0)]:q.add_argument('--'+k,type=int,default=n)
    q=cmds.add_parser('xml');q.add_argument('file');q.add_argument('id')
    cmds.add_parser('put').add_argument('file',nargs='?',default='-')
    cmds.add_parser('query').add_argument('selector')
    a=cli.parse_args()
    inp,work,out=[a.base/k if a.base else Path('/input' if k=='input' else '/app/'+k) for k in ('input','work','output')]
    if a.cmd=='inspect':return inspect(inp)
    if a.cmd=='schema':print(dump({'types':TYPES,'relations':REL}));return
    if a.cmd=='xml':return xml_check(inp,a.file,a.id)
    for p in (work,out):p.mkdir(exist_ok=True,parents=True)
    state_path=work/'state.json'
    if a.cmd=='scan':return initialize(a)
    s=load(state_path);c=load(work/'corpus.json')
    need(s and c,'run scan first')
    if a.cmd=='find':return search(a,c)
    if a.cmd=='query':
        q=s['queries'].get(a.selector) or parse(a.selector)
        g=load(out/'graph.json')
        print(dump(execute(dict({'id':'adhoc','question':'ad hoc'},**q),{x['id']:x for x in g['nodes']},{x['id']:x for x in g['edges']})))
        return
    if a.cmd=='put':
        raw=Path(a.file).read_bytes() if a.file!='-' else sys.stdin.buffer.read()
        batch=parse(raw.decode('utf-8-sig'))
        amend(s,batch)
        render(s,c,True)
        save(work/f"revision-{len(s['changes']):03}.json",batch)
        save(state_path,s)
    else:
        a=render(s,c,False)
        if a['errors'] or a['pending']:sys.exit(1)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    try:main()
    except (ValueError,KeyError,TypeError,OSError,AttributeError,ET.ParseError) as e:sys.exit(f'{type(e).__name__}: {e}')
