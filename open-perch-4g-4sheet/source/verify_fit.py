from pathlib import Path
import itertools,json,math
from shapely.geometry import Point,box,Polygon
from shapely.affinity import translate
S=Path(__file__).resolve().parent
d=json.loads((S/'fit.json').read_text('utf8'))
for state in d:
    t=state['check']
    assert t['checked']==87 and not any(t[k] for k in ['unchecked','count','pairs_not_checked','budget_exceeded','truncated','skipped_pairs'])
    assert len(state['boxes'])==87
b=d[0]['boxes']
for n in ['F','G','H','I','P']:
    for e1,e2 in zip(b[n],d[1]['boxes'][n]):
        assert math.isclose(e1[2]+160,e2[2])
def coords(k):return [[round(q,5) for q in e] for e in b[k]]
assert coords('RadioPCB')==[[-50,79.4,35],[50,81,109]]
assert coords('Battery')==[[-35.75,30.15,4],[35.75,49.85,51.5]]
assert coords('XIAO')==[[-8.9,15.6,80.5],[8.9,17.6,101.5]]
for i,(x,z) in enumerate(itertools.product([-47,47],[39,105]),1):
    u,v=b['Hex'+str(i)]
    assert math.isclose(u[1],81) and math.isclose(v[1],93) and math.isclose((u[0]+v[0])/2,x) and math.isclose((u[2]+v[2])/2,z)
    assert math.isclose(v[1]-u[1],12)
    assert all(math.isclose(t,k) for t,k in zip([b['Washer'+str(i)][0][1],b['Washer'+str(i)][1][1],b['Outer'+str(i)][0][1],b['Outer'+str(i)][1][1]],[93,94,96,97]))
for k in ['DCplug','LTElead','USBplug']:
    u,v=coords(k)
    opening=Polygon([(58,37),(85,37),(88,40),(88,104),(85,107),(58,107),(55,104),(55,40)])
    assert opening.contains(box(u[1],u[2],v[1],v[2]))
# Vertical extraction with roof off, leads disconnected and strap tails lifted clear.
q={k:coords(k) for k in b if k not in ['A','F','G','H','I','P','Battery','Cushion'] and not k.startswith(('Band','Tie'))}
q['25mm allowance for tall components']=[[-50,54.4,35],[50,79.4,109]]
lo,hi=coords('Battery');hi[2]=260
gaps=sorted((math.sqrt(sum(max(0,a-d,c-b)**2 for a,b,c,d in zip(lo,hi,p,r))),name) for name,(p,r) in q.items())
assert gaps[0][0]>=3.74,gaps[:2]
assert coords('Q')==[[-65,-174,0.15],[-63,-158,119]]
assert coords('S')==[[63,-174,0.15],[65,-158,119]]
assert coords('L')==[[-68,-176,108],[68,-174,184]]
assert coords('R')==[[-63,-157,29],[63,-143,43]]
assert coords('M')[1][0]==-63 and coords('N')[0][0]==63
assert coords('D')[1][0]==-63 and coords('E')[0][0]==63
assert coords('B')[1][1]==2 and coords('C')[0][1]==94
assert coords('B')[0][1]==0 and abs((b['R'][0][1]+b['R'][1][1])/2)==150
text=['Entrance 126 x 106 over floor, bay 126 x 92. Perch axial centre 150 from partition.','SolidCraft 87 bodies. Full interference check closed / lifted: 0 / 0. No omitted pairs.',
'4 x M3 spacers: length 12, centres x=+/-47 and z=39/105. Both 1 mm washers represented.',
'Rear protrusion of header pins 10, nominal gap to panel 3. Port windows clear of 3 example plug bodies.',
'Battery removal min lateral gap %.2f to %s. Tall component allowance 25. Wires, bag seam, real plug overmolds excluded.'%gaps[0],
'Board size and pitch estimated. No antenna or in-field focus test. No drill coordinates verified physically.']
(S/'fit-checks.txt').write_text('\n'.join(text)+'\n',encoding='utf8')
print(*text,sep='\n')