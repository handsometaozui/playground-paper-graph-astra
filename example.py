"""Synthetic paired corpus and fault-injection benchmark, never used by normal runs."""
from pathlib import Path
import sys,json,subprocess,os,hashlib,copy
import xml.etree.ElementTree as ET

def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def load(p):return json.loads(p.read_text(encoding='utf8'))
def run(base,*args,batch=None,code=0):
    proc=subprocess.run([sys.executable,str(Path(__file__).resolve().with_name('kg.py')),'--base',str(base),*args],
        input=json.dumps(batch,ensure_ascii=False) if batch is not None else None,encoding='utf8',capture_output=True,text=True,
        env=dict(os.environ,PYTHONUTF8='1'))
    assert proc.returncode==code,(args,proc.stdout,proc.stderr)
    return proc.stdout+proc.stderr if code else proc.stdout

def fixture(base):
    base.mkdir(parents=True,exist_ok=False)
    d=base/'input';d.mkdir()
    paragraphs=[
        ['Trial A uses infrared thermography (IRT) on Panel R.',
         'At noon Panel R reached 18 °C outside.',
         'In Trial A wind was associated with cooling.',
         'The local detector was named AX.'],
        ['Trial B uses infrared thermography on Panel R.',
         'At noon Panel R reached 22 °C indoors.',
         'In Trial B, shade may increase cooling.',
         'AX denotes an analysis protocol here.']]
    docs=[]; allrows=[]
    for i,values in enumerate(paragraphs):
        sid='AB'[i]
        metadata=dict(source_id=sid,doi='10.0000/demo-'+sid,title='Synthetic panel trial '+sid,authors=['Example '+sid],
             license='fictional training fixture',source_sha256=hashlib.sha256('\n'.join(values).encode()).hexdigest())
        docs.append(metadata)
        rows=[dict(source_id=sid,paragraph_id='p'+str(j),section='Methods' if j==1 else 'Results',text=x) for j,x in enumerate(values,1)]
        allrows+=rows
        save(d/('primary-material.json' if not i else 'secondary-material.json'),dict(metadata,paragraphs=rows))
    save(d/'corpus-manifest.json',{'sources':docs})
    save(d/'material.json',dict(docs[0],paragraphs=allrows))
    save(d/'case.json',{'case_id':'example','output_contract':{'required_fields':['case_id','graph','query_results','evidence','status','changes','uncertainty']}})
    (d/'task.md').write_text('Find shared methods and source-specific outcomes. Check ambiguous names.',encoding='utf8')
    return paragraphs

def node(k,t,label,*refs,**kw):return dict(id=k,type=t,label=label,refs=list(refs),**kw)
def edge(k,a,r,b,condition,ref,why,**kw):
    return dict(id=k,source=a,target=b,relation=r,condition=condition,refs=[ref],why=why,**kw)

def batch():
    nodes=[
        node('M','method','infrared thermography','A|p1::infrared thermography (IRT)','B|p1::infrared thermography',level='concept',
             aliases=['IRT'],merge_reason='A expands IRT explicitly. Both papers use the same technique name, instruments remain unspecified.'),
        node('TA','experiment','Trial A','A|p1::Trial A'),node('TB','experiment','Trial B','B|p1::Trial B'),
        node('PA','sample','Panel R','A|p2::Panel R'),node('PB','sample','Panel R','B|p2::Panel R'),
        node('VA','result','18 °C','A|p2::18 °C'),node('VB','result','22 °C','B|p2::22 °C'),
        node('W','variable','wind','A|p3::wind'),node('C','outcome','cooling','A|p3::cooling'),
        node('S','condition','shade','B|p3::shade'),node('CB','outcome','cooling','B|p3::cooling'),
        node('XA','instrument','AX','A|p4::detector was named AX'),node('XB','method','AX','B|p4::AX denotes an analysis protocol')]
    edges=[
        edge('e1','TA','uses','M','Trial A','A|p1::Trial A uses infrared thermography','Explicit use.'),
        edge('e2','TB','uses','M','Trial B','B|p1::Trial B uses infrared thermography','Explicit use.'),
        edge('e3','M','applied_to','PA','Trial A','A|p1::Trial A uses infrared thermography (IRT) on Panel R.','On links technique to sample.'),
        edge('e4','M','applied_to','PB','Trial B','B|p1::Trial B uses infrared thermography on Panel R.','B only.'),
        edge('e5','PA','has_value','VA','noon, outside','A|p2::At noon Panel R reached 18 °C outside.','Outdoor measurement.',value='18',unit='°C',metric='temperature'),
        edge('e6','PB','has_value','VB','noon, indoors','B|p2::At noon Panel R reached 22 °C indoors.','Indoor measurement.',value='22',unit='°C',metric='temperature'),
        edge('e7','W','associated_with','C','Trial A','A|p3::wind was associated with cooling','Association only.'),
        edge('e8','S','increases','CB','Trial B','B|p3::shade may increase cooling','Tentative author statement.',strength='hypothesis',
             uncertainty='No direct causal inference.',review='Shade is the subject. May expresses uncertainty.')]
    decisions=[dict(id='d1',nodes=['PA','PB'],action='separate',reason='Local panel labels only. No shared sample ID.'),
        dict(id='d2',nodes=['XA','XB'],action='separate',reason='Instrument versus protocol.'),
        dict(id='d3',nodes=['C','CB'],action='unresolved',reason='Same noun, unclear outcome definitions.')]
    qs=[dict(id='Q1',question='Which technique do both studies use?',mode='shared',type='method',direction='in',relation='uses'),
        dict(id='Q2',question='What temperature was measured outside?',mode='select',where='outside',relation='has_value'),
        dict(id='Q3',question='How is Trial B connected to its reading?',mode='path',node='TB',to='VB',source_id='B',hops=3),
        dict(id='Q4',question='Does the trial establish wind causes cooling?',mode='neighbors',node='W',relation='causes'),
        dict(id='Q5',question='Which AX is meant?',mode='neighbors',node='AX'),
        dict(id='Q6',question='Which samples received IRT by study?',mode='compare',node='IRT',relation='applied_to',direction='out')]
    return dict(nodes=nodes,edges=edges,decisions=decisions,queries=qs,status='success',
          gaps=[dict(id='G1',item='causal wind effect',scope='A p3',reason='Only association reported.')],
          change='Two-source extraction, panel and AX senses kept local.')

def demo(base):
    fixture(base)
    run(base,'scan')
    corpus=load(base/'work/corpus.json')
    assert len(corpus['paragraphs'])==8 and all(len(r['also_in'])==1 for r in corpus['paragraphs'])
    assert corpus['sources']['B']['authors']==['Example B']
    good=batch()
    run(base,'put',batch=good)
    print(run(base,'check'))
    q=load(base/'output/queries.json')
    assert [x['edges'] for x in q[:3]]==[['e1','e2'],['e5'],['e2','e4','e6']]
    assert q[3]['status']=='unknown' and q[4]['status']=='ambiguous'
    assert q[5]['groups']=={'A':['e3'],'B':['e4']}
    assert json.loads(run(base,'query','Q3'))==q[2]
    g=load(base/'output/graph.json')
    assert len(g['nodes'])==13 and len(g['edges'])==8
    assert load(base/'output/result.json')['status']=='success'
    # Same eight local rows. Name-only grouping versus explicit adjudication.
    names=[n['label'].lower() for n in good['nodes']]
    collisions=len(names)-len(set(names))
    assert collisions==3
    print('Name-only grouping would collapse',collisions,'pairs. One concept merged across papers, 3 pairs kept separate or unresolved.')
    corrupted=copy.deepcopy(good)
    corrupted['nodes'][3].update(refs=['A|p2::Panel R','B|p2::Panel R'],level='concept',merge_reason='same spelling')
    corrupted['edges'][0]['refs']=['B|p1::Trial B uses infrared thermography']
    corrupted['edges'][1]['refs']=['B|p1::Trial B uses laser optics']
    corrupted['edges'][5]['value']='28'
    corrupted['edges'][6]['relation']='causes'
    corrupted['edges'][7]['strength']='direct'
    corrupted['edges'][7].pop('review')
    run(base,'put',batch=corrupted)
    audit=load(base/'output/audit.json')
    diag=audit['errors']+audit['pending']
    for message in ['cannot pool','both endpoints','quote mismatch','unsupported numbers','association to causation','verify attribution']:
        assert any(message in x for x in diag),(message,diag)
    assert audit['status']=='partial'
    run(base,'check',code=1)
    print('PASS six injected fault classes, including repeated paragraph IDs and hypothesis promotion')
    good['change']='Restore sourced graph after controlled faults.'
    run(base,'put',batch=good)
    run(base,'check')
    assert load(base/'output/graph.json')==g and load(base/'output/queries.json')==q
    ET.parse(base/'output/graph.graphml')
    print('PASS paper graph: 13 nodes, 8 edges, 6 queries and stable rebuild.')
    print('Inspect',base/'output')

if __name__=='__main__':demo(Path(sys.argv[1]))
