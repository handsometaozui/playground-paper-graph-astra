"""Evidence validation, entity resolution and directed multigraph queries."""
from collections import defaultdict,deque
import re,json,hashlib
from corpus import key,span,need,norm
TYPES='person organization concept method model material sample substance process task dataset population condition experiment intervention outcome metric result finding limitation instrument paper software variable other'.split()
REL={
 'uses':'user → method, material or tool','instance_of':'instance → concept',
 'applied_to':'method → task or object','evaluated_on':'method → dataset/population',
 'measures':'method or experiment → metric','reports':'study or method → result/finding',
 'has_value':'object or metric → value node','compared_with':'focal → comparator, no direction of effect',
 'outperforms':'winner → comparator for a particular metric',
 'higher_than':'higher → lower','lower_than':'lower → higher',
 'associated_with':'one variable → other, noncausal','predicts':'predictor → outcome',
 'increases':'intervention → increased outcome','decreases':'intervention → decreased outcome',
 'causes':'stated cause → effect','supports':'evidence → finding','contradicts':'evidence → finding',
 'part_of':'component → whole','produces':'producer → product','limited_by':'subject → limitation',
 'authored':'person → paper','recommends':'source → proposed practice','other':'supply relation_label'
}
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def fingerprint(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def numeric(t):
    return {re.sub(r'\s','',m).replace('−','-').replace('％','%') for m in
       re.findall(r'(?<![A-Za-z0-9.])[+−-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*[%％]?',str(t))}
def mentioned(name,t):
    return bool(re.search(('(?<![a-z0-9])' if re.match('[a-z0-9]',key(name)) else '')+
        re.escape(key(name))+('(?![a-z0-9])' if re.search('[a-z0-9]$',key(name)) else ''),key(t)))
def forms(n):return [n['label']]+n['aliases']
def strong(x):return isinstance(x,str) and len(x.strip())>=4
def records(obj,lookup,docs):
    refs=obj.get('refs')
    need(isinstance(refs,list) and refs,'missing evidence')
    ev=[span(r,lookup) for r in refs]
    for e in ev:
        e['doi']=docs[e['source_id']].get('doi')
    need(any(e['role']=='support' for e in ev),'need support quote')
    return ev

def entity(n,lookup,docs):
    need(n.get('type') in TYPES,'unknown type')
    need(n.get('label') and isinstance(n['label'],str),'need label')
    ev=records(n,lookup,docs)
    level=n.get('level','local')
    need(level in ('local','concept'),'level must be local or concept')
    src=sorted({e['source_id'] for e in ev})
    aliases=n.get('aliases',[])
    need(isinstance(aliases,list) and all(isinstance(a,str) and a.strip() for a in aliases),'aliases array required')
    if len(src)>1:
        need(level=='concept' and n['type'] not in ('sample','experiment','result','finding','population','dataset','condition','paper'),
             'cannot pool study instances, samples, datasets or results')
        need(strong(n.get('merge_reason')),'justify concept merge')
    if level=='concept' and n['type'] in ('sample','result','experiment','finding','condition'):
        raise ValueError('study-specific type must be local')
    if aliases:need(strong(n.get('alias_reason') or n.get('merge_reason')),'explain aliases')
    attested={}
    for s in src:
        texts=[e['quote'] for e in ev if e['source_id']==s and e['role']=='support']
        attested[s]=[a for a in [n['label']]+aliases if any(mentioned(a,t) for t in texts)]
        need(attested[s],'label or alias missing in support '+s)
    for a in aliases:need(any(a in v for v in attested.values()),'unattested alias '+a)
    out={k:n[k] for k in ('id','label','type','description','alias_reason','merge_reason','external_id','qualifiers') if k in n}
    strength=n.get('strength','direct')
    need(strength in ('direct','indirect','uncertain'),'bad entity strength')
    out.update(aliases=aliases,source_ids=src,level=level,evidence=ev,attested=attested,strength=strength)
    return out

def relation(r,nodes,lookup,docs):
    a,b=r['source'],r['target']
    need(a in nodes and b in nodes,'missing endpoint')
    need(a!=b,'self loop, check identity')
    rel=r['relation']
    need(rel in REL,'unknown relation')
    if rel=='other':need(r.get('relation_label'),'specify relation_label')
    ev=records(r,lookup,docs)
    src={e['source_id'] for e in ev}
    need(len(src)==1,'one paper per edge, split cross-study evidence')
    sid=next(iter(src))
    need(all(sid in nodes[k]['source_ids'] for k in (a,b)),'both endpoints need mentions in '+sid)
    need(strong(r.get('why')) and norm(r.get('condition','')),'supply why and condition')
    strength=r.get('strength','direct')
    need(strength in ('direct','indirect','hypothesis','secondary','uncertain','conflict'),'bad strength')
    polarity=r.get('polarity','positive')
    need(polarity in ('positive','negative','not_significant','uncertain'),'bad polarity')
    if strength=='conflict':
        need(any(e['role']=='counter' for e in ev) and strong(r.get('uncertainty')),'conflict needs counter and uncertainty')
    primary=' '.join(e['quote'] for e in ev if e['role']=='support')
    text=' '.join(e['quote'] for e in ev if e['role']!='counter')
    need(strength!='direct' or all(any(mentioned(x,text) for x in nodes[k]['attested'][sid]) for k in (a,b)),
         'direct relation requires both names, include context for anaphora')
    if rel in ('higher_than','lower_than','outperforms'):need(r.get('metric'),'comparison requires metric')
    if rel=='instance_of':need(nodes[b]['level']=='concept','instance_of must point to a concept')
    stated=' '.join(str(r.get(k,'')) for k in ('condition','metric','value','statement','qualifiers'))
    extra=numeric(stated)-numeric(text)
    need(not extra,'unsupported numbers '+str(sorted(extra)))
    flags=[]
    if rel in ('causes','increases','decreases') and re.search(r'correlat|associat|observational|相关|关联',primary,re.I):flags.append('association to causation')
    if strength=='direct' and re.search(r'\b(may|might|could|suggests?|possibly|perhaps|previous work|et al\.)\b|可能|或许|据报道|既往研究',primary,re.I):flags.append('verify attribution or hedge')
    if polarity=='positive' and re.search(r'\b(no|not|without|never|failed to)\b|无显著|不显著|未见|没有|未能',primary,re.I):flags.append('negation or non-significance')
    if rel in ('outperforms','higher_than','lower_than','causes','increases','decreases','predicts'):
        flags.append('check direction and comparator')
    if r.get('value') is not None and (numeric(r['value'])-numeric(primary) or len(numeric(primary))>1):
        flags.append('verify metric, group and value binding')
    if r.get('unit') and r['unit'] not in text:flags.append('unit mismatch')
    if any(len(e['quote'])>350 for e in ev):flags.append('shorten evidence')
    out={k:r[k] for k in ['id','source','target','relation','relation_label','condition','statement','why','metric','value','unit','qualifiers','review','uncertainty'] if k in r}
    out.update(strength=strength,polarity=polarity,source_id=sid,evidence=ev)
    return out,flags

def validate(state,corpus):
    docs=corpus['sources']
    lookup={(r['source_id'],r['paragraph_id']):r for r in corpus['paragraphs']}
    nodes={};edges={};errors=[];pending=[];checks={};identity=[];warnings=[]
    handled=set();by_name=defaultdict(set);signatures={};groups=defaultdict(list)
    for k,v in state['nodes'].items():
        try:
            n=entity(v,lookup,docs)
            nodes[k]=n
            for a in forms(n):by_name[key(a)].add(k)
            if n['aliases'] or len(n['source_ids'])>1:
                identity.append(dict(action='merge' if len(n['source_ids'])>1 else 'alias',nodes=[k],
                    reason=n.get('merge_reason') or n.get('alias_reason'),forms=n['attested'],evidence=n['evidence']))
        except (KeyError,ValueError,TypeError,AttributeError) as e:errors.append(k+' '+str(e))
    for d in state['decisions'].values():
        try:
            pair=d['nodes']
            need(len(pair)==2 and len(set(pair))==2 and set(pair)<=set(nodes),'need two valid distinct nodes')
            need(d['action'] in ('separate','unresolved','related') and strong(d.get('reason')),'state identity decision and basis')
            handled.add(tuple(sorted(pair)))
            identity.append(dict(d,evidence=[e for n in pair for e in nodes[n]['evidence']]))
        except (KeyError,TypeError,ValueError) as e:errors.append(d['id']+' '+str(e))
    for name,items in by_name.items():
        for a in items:
            for b in items:
                if a<b and (a,b) not in handled:pending.append(f'alias {name} needs decision {a}/{b}')
    for k,v in state['edges'].items():
        try:
            r,flags=relation(v,nodes,lookup,docs)
            checks[k]=flags
            if flags and not strong(r.get('review')):
                pending.append(k+' '+', '.join(flags));continue
            sig=tuple(norm(r.get(x,'')) for x in ('source_id','source','target','relation','relation_label','condition','metric','value','unit','polarity','strength','qualifiers'))
            need(sig not in signatures,'duplicate edge '+str(signatures.get(sig))+' merge refs')
            signatures[sig]=k
            family='direction' if r['relation'] in ('lower_than','higher_than') else r['relation']
            groups[(r['source_id'],r['source'],r['target'],family,key(r['condition']),key(r.get('metric','')))].append(r)
            edges[k]=r
        except (KeyError,ValueError,TypeError,AttributeError) as e:errors.append(k+' '+str(e))
    for batch in groups.values():
        if len({(r['relation'],str(r.get('value')),r['polarity']) for r in batch})>1:
            for r in batch:
                if r['strength']!='conflict' and not strong(r.get('uncertainty')):
                    pending.append(r['id']+' conflicting values or polarity, separate conditions or document conflict')
                    edges.pop(r['id'],None)
    linked={e[k] for e in edges.values() for k in ('source','target')}
    if set(nodes)-linked:warnings.append('isolated '+str(sorted(set(nodes)-linked)))
    return nodes,edges,identity,{'errors':errors,'pending':pending,'warnings':warnings,'checks':checks}

def execute(q,nodes,edges):
    """Execute a saved selector; multi-hop paths retain the original edge directions."""
    allowed={'id','question','mode','node','to','direction','source_id','relation','type','target_type','where','strength','polarity','hops','limit','cross'}
    need(set(q)<=allowed,'unsupported selector '+str(set(q)-allowed))
    mode=q.get('mode','select')
    need(mode in ('select','neighbors','path','shared','compare'),'bad query mode')
    direction=q.get('direction','out' if mode=='path' else 'both')
    need(direction in ('out','in','both'),'bad direction')
    if 'relation' in q:need(q['relation'] in REL,'unknown relation')
    if 'cross' in q:need(mode=='path' and isinstance(q['cross'],bool),'cross requires a path and boolean')
    limit=q.get('limit',60);hops=q.get('hops',3)
    need(isinstance(limit,int) and 1<=limit<=500 and isinstance(hops,int) and 1<=hops<=5,'limit 1..500, hops 1..5')
    result=dict(id=q['id'],question=q['question'],executed=True,selector=q,status='unknown',
                nodes=[],edges=[],paths=[],evidence=[],uncertain=[],groups={},truncated=False)
    def resolve(token):
        if token in nodes:return [token]
        return [k for k,n in nodes.items() if key(token) in {key(a) for a in forms(n)} and
                (not q.get('source_id') or q['source_id'] in n['source_ids'])]
    start=None;end=None
    for k in ('node','to'):
        if k in q:
            found=resolve(q[k])
            if len(found)!=1:
                result.update(status='ambiguous' if found else 'unknown',candidates=found,reason='name has multiple meanings' if found else 'no matching entity')
                result['candidate_evidence']=[dict(owner=n,**e) for n in found for e in nodes[n]['evidence']]
                return result
            if k=='node':start=found[0]
            else:end=found[0]
    if mode in ('neighbors','compare','path'):need(start,'missing node')
    if mode=='path':need(end and end!=start,'need distinct destination')
    if end and not start:need(mode=='select' and direction=='out','supply node for destination search, or use direction out')
    if 'type' in q:need(q['type'] in TYPES and mode!='path','type is for non-path focus nodes')
    if 'target_type' in q:need(q['target_type'] in TYPES,'invalid target_type')
    chosen=[];ids=set()
    def ok(e):
        return (all(e.get(k)==q[k] for k in ('source_id','strength','polarity','relation') if k in q)
                and (not q.get('target_type') or nodes[e['target']]['type']==q['target_type'])
                and (not q.get('where') or key(q['where']) in key(e.get('condition','')+' '+e.get('metric',''))))
    pool=[e for e in edges.values() if ok(e)]
    if mode=='path':
        links=defaultdict(list)
        for e in pool:
            if direction!='in':links[e['source']].append((e['target'],e))
            if direction!='out':links[e['target']].append((e['source'],e))
        todo=deque([(start,[start],[])]);visits=0;clipped=False
        while todo and len(result['paths'])<limit and visits<5000:
            current,path,trail=todo.popleft();visits+=1
            if current==end:
                result['paths'].append(dict(nodes=path,edges=[e['id'] for e in trail],sources=[e['source_id'] for e in trail]))
                chosen.extend(trail);continue
            if len(trail)<hops:
                for next_id,edge in links[current]:
                    if trail and edge['source_id']!=trail[-1]['source_id'] and not q.get('cross'):continue
                    if len(todo)>=5000:clipped=True;continue
                    if next_id not in path:todo.append((next_id,path+[next_id],trail+[edge]))
        result['truncated']=bool(todo) or clipped
    else:
        focus={start} if start else set(nodes)
        if mode=='shared':focus={n for n in focus if len(nodes[n]['source_ids'])>=2}
        if q.get('type'):focus={n for n in focus if nodes[n]['type']==q['type']}
        if mode=='shared' and any(k in q for k in ('relation','target_type','where','strength','polarity','to')):
            supported=defaultdict(set)
            for e in pool:
                if direction!='in' and (not end or end==e['target']):supported[e['source']].add(e['source_id'])
                if direction!='out' and (not end or end==e['source']):supported[e['target']].add(e['source_id'])
            focus={k for k in focus if len(supported[k])>=2}
        for e in pool:
            if (direction!='in' and e['source'] in focus and (not end or e['target']==end)) or (
                direction!='out' and e['target'] in focus and (not end or e['source']==end)):
                chosen.append(e)
        result['truncated']=len(chosen)>limit
        chosen=chosen[:limit]
        if mode=='shared' and not any(k in q for k in ('relation','target_type','where','source_id','strength','polarity','to')):
            ids.update(sorted(focus)[:limit])
    chosen=list({e['id']:e for e in chosen}.values())
    for e in chosen:
        ids.update([e['source'],e['target']])
        result['groups'].setdefault(e['source_id'],[]).append(e['id'])
        if e['strength']!='direct' or e['polarity']!='positive' or e.get('uncertainty'):result['uncertain'].append(e['id'])
    result['nodes']=sorted(ids)
    result['edges']=[e['id'] for e in chosen]
    result['evidence']=[dict(owner=obj['id'],**v) for obj in chosen+[nodes[n] for n in sorted(ids)]
                        for v in obj['evidence'] if not q.get('source_id') or v['source_id']==q['source_id']]
    if chosen or ids:
        result['status']='qualified' if result['uncertain'] or mode=='path' else 'supported'
        result['reason']='paths show connectivity, not causality or transfer of conditions' if mode=='path' else 'see source-separated groups and evidence'
        if mode=='compare' and len(result['groups'])<2:result.update(status='incomplete',reason='fewer than two sources for comparison')
    else:
        result['reason']='no matching supported edge in indexed scope; absence is not negation'
        if start:
            nearby=[e for e in edges.values() if start in (e['source'],e['target']) and
                    (not q.get('source_id') or q['source_id']==e['source_id'])][:4]
            result['context_only']=[dict(id=e['id'],relation=e['relation'],strength=e['strength'],polarity=e['polarity'],evidence=e['evidence']) for e in nearby]
    return result
