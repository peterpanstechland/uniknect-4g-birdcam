import json,math,os,itertools
from pathlib import Path
from xml.etree import ElementTree as ET
import ezdxf, shapely as shp
from shapely.geometry import Point,Polygon,LineString,box
from shapely.affinity import translate
S=Path(__file__).resolve().parent
R=S.parent
os.chdir(R)
data=json.loads((S/'geometry.json').read_text('utf8'))
parts={p['id']:p for p in data['parts']}
labels={k:p['name'] for k,p in parts.items()}
testlog=[]
def record(text):
    testlog.append(text); print(text)
def capvals(s):
    x,y,w,h=[s[k] for k in 'xywh']
    r=min(w,h)/2
    return (x-w/2+r,y-h/2+r),(x+w/2-r,y+h/2-r),r
def boundary(s,q=64):
    if s['kind']=='poly':return Polygon(s['p'])
    if s['kind']=='circle':return Point(s['x'],s['y']).buffer(s['d']/2,quad_segs=q)
    a,b,r=capvals(s)
    return LineString([a,b]).buffer(r,quad_segs=q)
def area(s):
    if s['kind']=='poly':return Polygon(s['p']).area
    if s['kind']=='circle':return math.pi*s['d']**2/4
    a,b,r=capvals(s)
    return math.pi*r*r+2*r*math.dist(a,b)
def pr(shapes,q=64):
    out,*inner=[boundary(s,q) for s in shapes]
    return Polygon(out.exterior.coords,[p.exterior.coords for p in inner])
def bbox(shapes):return boundary(shapes[0]).bounds
def size(shapes):
    x,y,X,Y=bbox(shapes)
    return X-x,Y-y
def f(n):
    return ('%.7f'%n).rstrip('0').rstrip('.') or '0'
def drawing_xml(shape,tx,ty,H,attrs=''):
    def x(z):return f(tx+z)
    def y(z):return f(H-ty-z)
    if shape['kind']=='poly':
        v=' '.join(x(i)+','+y(j) for i,j in shape['p'])
        return f'<polygon points="{v}" {attrs}/>'
    X,Y=shape['x'],shape['y']
    if shape['kind']=='circle':
        return f'<circle cx="{x(X)}" cy="{y(Y)}" r="{f(shape["d"]/2)}" {attrs}/>'
    w,h=shape['w'],shape['h'];r=min(w,h)/2
    return f'<rect x="{x(X-w/2)}" y="{y(Y+h/2)}" width="{f(w)}" height="{f(h)}" rx="{f(r)}" ry="{f(r)}" {attrs}/>'
def cad_shape(sp,s,tx,ty):
    opts={'layer':'CUT'}
    if s['kind']=='circle':
        sp.add_circle((tx+s['x'],ty+s['y']),s['d']/2,dxfattribs=opts)
    elif s['kind']=='poly':
        sp.add_lwpolyline([(tx+x,ty+y) for x,y in s['p']],close=True,dxfattribs=opts)
    else:
        (i,j),(u,v),r=capvals(s)
        if s['w']>s['h']:
            pts=[(i,j-r,0),(u,v-r,1),(u,v+r,0),(i,j+r,1)]
        else:
            pts=[(i+r,j,0),(u+r,v,1),(u-r,v,0),(i-r,j,1)]
        sp.add_lwpolyline([(x+tx,y+ty,b) for x,y,b in pts],format='xyb',close=True,dxfattribs=opts)
def draw(out,tiles,W,H,minimum):
    out.parent.mkdir(parents=True,exist_ok=True)
    d=ezdxf.new('R2010',units=4)
    d.header['$MEASUREMENT']=1
    d.layers.add('CUT',color=1)
    sp=d.modelspace()
    vx,vy=0,0
    vw,vh=W-2*vx,H-2*vy
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(vw)}mm" height="{f(vh)}mm" viewBox="0 0 {f(vw)} {f(vh)}">','<g id="CUT" stroke="#ff0000" fill="none" stroke-width="0.05">']
    om=[];intended=[]
    for shapes,X,Y in tiles:
        x,y,_,_=bbox(shapes);tx,ty=X-x,Y-y
        single=pr(shapes)
        assert single.is_valid,shp.is_valid_reason(single)
        footprint=translate(boundary(shapes[0]),tx,ty)
        assert box(minimum-.0001,minimum-.0001,W-minimum+.0001,H-minimum+.0001).covers(footprint)
        for other in om:assert footprint.distance(other)>=minimum-1e-5,(footprint.bounds,other.bounds,footprint.distance(other))
        om.append(footprint)
        for s in shapes[1:]+shapes[:1]:
            lines.append(drawing_xml(s,tx-vx,ty-vy,vh))
            cad_shape(sp,s,tx,ty)
            intended.append((translate(boundary(s),tx,ty),area(s)))
    lines+=['</g>','</svg>']
    out.with_suffix('.svg').write_text('\n'.join(lines),encoding='utf8')
    d.saveas(str(out.with_suffix('.dxf')))
    d2=ezdxf.readfile(str(out.with_suffix('.dxf')))
    m2=d2.modelspace()
    assert d2.units==4 and len(m2)==len(intended) and not d2.audit().has_errors
    root=ET.parse(out.with_suffix('.svg')).getroot()
    assert len(root[0])==len(m2)
    for node,(expected,_) in zip(root[0],intended):
        if node.tag.endswith('polygon'):
            pts=[tuple(map(float,x.split(','))) for x in node.attrib['points'].split()]
            chk=Polygon([(x+vx,H-y-vy) for x,y in pts])
        else:
            if node.tag.endswith('rect'):
                x,y,w,h=[float(node.attrib[z]) for z in ('x','y','width','height')]
                assert float(node.attrib['rx'])==float(node.attrib['ry'])==min(w,h)/2
                chk=boundary(dict(kind='slot',x=x+w/2,y=H-y-h/2,w=w,h=h))
                assert chk.is_valid and chk.hausdorff_distance(expected)<.00001
                continue
            assert node.tag.endswith('circle')
            cx,cy,rad=[float(node.attrib[z]) for z in ('cx','cy','r')]
            chk=Point(cx+vx,H-cy-vy).buffer(rad,quad_segs=64)
        assert chk.is_valid and chk.hausdorff_distance(expected)<.00001
    for e,(expected,mm) in zip(m2,intended):
        if e.dxftype()=='LWPOLYLINE':
            assert e.closed
            obj=Polygon([(v.x,v.y) for v in ezdxf.path.make_path(e).flattening(0.001)])
        else:
            assert e.dxftype()=='CIRCLE'
            obj=Point(e.dxf.center.x,e.dxf.center.y).buffer(e.dxf.radius,quad_segs=256)
        assert obj.is_valid and obj.boundary.hausdorff_distance(expected.boundary)<0.005
        assert abs(obj.area-mm)<.12,(out,obj.area,mm)
    extents=shp.union_all(om).bounds
    record("  %.3f mm nearest edge, %.3f mm between parts, %.1f%% net material" % (min(extents[0],extents[1],W-extents[2],H-extents[3]),min(i.distance(j) for i,j in itertools.combinations(om,2)),sum(pr(sh).area for sh,_,_ in tiles)*100/W/H))

    record('%s : %d paths, bounds %.3f, %.3f, %.3f, %.3f' % (out,len(m2),*extents))
    return len(m2)


def rotate(a,t):
    if not t:return a
    co,si=math.cos(t*math.pi/180),math.sin(t*math.pi/180)
    def rot(x,y):return round(co*x-si*y,10),round(co*y+si*x,10)
    if a['kind']=='poly':return dict(kind='poly',p=[rot(*pt) for pt in a['p']])
    x,y=rot(a['x'],a['y'])
    b=dict(a,x=x,y=y)
    if a['kind']=='slot':
        assert t % 90 == 0
        if t%180:b.update(w=a['h'],h=a['w'])
    return b
edge=44*math.sqrt(2)
sheets=[
    {'A':(7,5,90),'J':(7,158,0),'W':(59,158,0),'K':(111,160,0),'Q':(167,158,90),'S':(167,178.5,90)},
    {'F':(7,4.5,90),'D':(5,119,90),'M':(129,119,0),'U1':(196,142.85,0),'U2':(196,158.85,0),'T':(129,176,90),'P':(254,177,0)},
    {'G':(7,5.5,90),'E':(5,119,90),'N':(129,119,0),'V1':(196,142.85,0),'V2':(196,158.85,0),'Y':(129,176,90)},
    {'C':(5,4.5,0),'B':(159,4.5,0),'L':(82,119.5,180),'H':(5,195-edge,45),'I':(295-edge,195-edge,-45)}]
ids=[k for sh in sheets for k in sh]
assert len(ids)==len(set(ids))==len(parts)==24 and set(ids)==set(parts)
def backplate(X=94,Z=66,shift=0):
    return [dict(s,x=shift+math.copysign(X/2,s['x']),y=72+math.copysign(Z/2,s['y']-72)) if s['kind']=='slot' else s for s in parts['C']['shapes']]
def tile(k,p,alt=None):
    x,y,t=p
    a=alt if k=='C' and alt is not None else parts[k]['shapes']
    return ([rotate(s,t) for s in a] if t else a,x,y)
def tiles(sheet,alt=None):
    return [tile(k,p,alt) for k,p in sheet.items()]
names=['01-Floor','02-Left','03-Right','04-Corners']
counts=[draw(Path('cut')/name,tiles(sheet),300,200,4) for name,sheet in zip(names,sheets)]
assert sum(counts)==77
alt=backplate(80,79,5)
assert draw(Path('alternative/04-SideTabs'),tiles(sheets[3],alt),300,200,4)==counts[-1]
def rect(x,y,w,h):return {'kind':'poly','p':[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]}
ga=[rect(0,0,26,20),rect(3.875,8.925,18.25,2.15)]
gb=[{'kind':'poly','p':[(0,0),(26,0),(26,18),(22,18),(22,19.85),(4,19.85),(4,18),(0,18)]},dict(kind='circle',x=13,y=9,d=3.6)]
assert draw(Path('test/Fit-64x28'),[(ga,4,4),(gb,34,4)],64,28,4)==4
# Cut the test coupons first in the discarded centre of sheet 03's service opening.
window,tx,ty=tile('E',sheets[2]['E'])
x,y,_,_=bbox(window)
pocket=translate(boundary(window[1]),tx-x,ty-y)
for p,i in ((ga,24),(gb,54)):
    piece=translate(pr(p),i,162.5)
    assert pocket.contains(piece) and pocket.boundary.distance(piece)>6.4
record('Test coupons fit in sheet 03 offcut, at sheet coordinates (52,27.5) from upper left.')
for k,p in parts.items():
    sh=p['shapes']
    w,h=size(sh)
    a=area(sh[0])-sum(area(x) for x in sh[1:])
    m=next(b for b in data['measured'] if b['name']==k)
    assert m['closed'] and abs(m['volume_mm3']-a*2)<.0001
    sep=min((a.boundary.distance(b.boundary) for a,b in itertools.combinations(map(boundary,sh),2)),default=9999)
    assert sep>2.9999,(k,sep)
    record('%s   %.3f x %.3f   2 mm   %d openings'%(k,w,h,len(sh)-1))
assert data['dof']==[0]*24
for z in data['interference']:
    assert z['checked']==25 and not any(z[k] for k in ['unchecked','count','pairs_not_checked','budget_exceeded','skipped_pairs','truncated'])
assert len(data['holes'])==20
for h in data['holes']:
    fr=parts[h['body']]['frame']
    vec=[a-b for a,b in zip(h['center'],fr['origin'])]
    x,y,n=[sum(a*b for a,b in zip(vec,fr[k])) for k in ['u','v','n']]
    assert (abs(n)<.001 or abs(n-2)<.001) and abs(h['depth']-2)<.001 and h['through']
    assert sum(s['kind']=='circle' and math.dist([x,y,h['diameter']],[s['x'],s['y'],s['d']])<.001 for s in parts[h['body']]['shapes'][1:])==1
assert not pr(parts['L']['shapes']).intersects(box(-62.9999,2.001,62.9999,107.999))
for board,coords in [(backplate(),[(-47,39),(-47,105),(47,39),(47,105)]),(alt,[(-35,32.5),(-35,111.5),(45,32.5),(45,111.5)])]:
    assert [(p['x'],p['y']) for p in board if p['kind']=='slot']==coords
    for x,y in coords:
        assert not Point(x,y).buffer(1.5).intersects(pr(board))
        assert Polygon(board[0]['p']).contains(Point(x,y).buffer(7))
        assert Point(x,y).buffer(7).contains(next(boundary(s) for s in board if s['kind']=='slot' and s['x']==x and s['y']==y))
record('4 sheets 300 x 200 x 2 mm, 77 paths = 24 profiles + 53 apertures. SVG and DXF checked. 4 mm minimum part spacing.')
record('04-SideTabs replaces 04-Corners ONLY for the side-tab version. Both sets of slots are provisional. Verify 1:1 print before cutting.')
record('25 CAD bodies, 24 sketches DOF 0. Full interference checks 0. Round through holes 20. Check actual acrylic and kerf.')
(S/'checks.txt').write_text('\n'.join(testlog)+'\n',encoding='utf8')
