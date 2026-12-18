from pathlib import Path
import sys
sys.dont_write_bytecode=True
from laser import ga,gb,sheets,tile,parts,size,bbox,R,backplate,labels,names
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import fitz
for name,f in [('Y','msyh'),('B','msyhbd')]:
    pdfmetrics.registerFont(TTFont(name,'C:/Windows/Fonts/'+f+'.ttc',subfontIndex=0))
pdf=R/'output/pdf/OpenPerch-4G-A4.pdf'
pdf.parent.mkdir(parents=True,exist_ok=True)
c=canvas.Canvas(str(pdf),pagesize=(210*mm,297*mm),pageCompression=1)
c.setTitle('4G 观鸟屋 | 四张板装配与后板孔位纸样')
green='#166550';ink='#173332';white='#FFFFFF';muted='#476562';orange='#AE511B';pale='#EBF5EF'
def tx(x,y,s,t,col=ink,b=False,mid=False,m=185):
    c.setFillColor(HexColor(col));font='B' if b else 'Y';c.setFont(font,s)
    w=pdfmetrics.stringWidth(t,font,s)
    assert w<=m and x+w*(.5 if mid else 1)<206,(t,w)
    (c.drawCentredString if mid else c.drawString)(x,y,t)
def box(x,y,w,h,color):
    c.setFillColor(HexColor(color));c.roundRect(x,y,w,h,1.6,stroke=0,fill=1)

light='#B8D2C9';gold='#F4B55F';slate='#2E3640'
def pen(color=ink,w=.25):
    c.setStrokeColor(HexColor(color));c.setLineWidth(w)
def line(x,y,a,b,color=light,w=.25):
    pen(color,w);c.line(x,y,a,b)
def fill(col):c.setFillColor(HexColor(col))
def header(num,sect,heading):
    c.scale(mm,mm)
    tx(13,282,3.2,'OPEN PERCH     /     4G',green,True)
    tx(132,282,3.13,sect,muted,True)
    line(13,278.5,197,278.5,green,.42)
    tx(13,267,7.1,heading,ink,True)
    line(13,16.5,197,16.5)
    tx(13,10,3,'LASERBOX   /   300 × 200 × 2 mm    ·    图纸尺寸均为毫米',muted)
    tx(179,10,3.14,'0%d   /   05'%num,green,True)
def para(x,y,a,body,width=183):
    tx(x,y,4.15,a,green,True,m=width)
    for j,t in enumerate(body):tx(x,y-6.5-j*5.7,3.36,t,ink,m=width)
def panel(sh,x,y,g=1,paint=None,lw=.2):
    c.saveState();c.translate(x,y);c.scale(g,g)
    for i,s in enumerate(sh):
        pen(ink,lw/g)
        if paint:fill(paint if i==0 else white)
        mode=int(bool(paint))
        if s['kind']=='poly':
            a=c.beginPath();a.moveTo(*s['p'][0])
            for pt in s['p'][1:]:a.lineTo(*pt)
            a.close();c.drawPath(a,stroke=1,fill=mode)
        elif s['kind']=='slot':
            w,h=s['w'],s['h']
            c.roundRect(s['x']-w/2,s['y']-h/2,w,h,min(w,h)/2,stroke=1,fill=mode)
        else:c.circle(s['x'],s['y'],s['d']/2,stroke=1,fill=mode)
    c.restoreState()
header(1,'装配指南     /     总览','一座能装进三件设备的观鸟屋')
c.drawImage('Perch4G-Front.png',13,166,92,92)
c.drawImage('Perch4G-Detail.png',107,166,90,92,preserveAspectRatio=True)
tx(13,159.2,3.21,'前廊    进深 174，栖杆轴线离相机隔板 150。',green,True)
tx(107,159.2,3.21,'后舱    隐藏屋顶和右壁，蓝色是电池。',green,True)
box(13,133,184,19,pale)
for x,h,t in [(18,'外形，含底筋和屋檐','155 × 286 × 199'),(88,'门口净宽 × 净高','126 × 106'),(148,'设备后舱净宽 × 深','126 × 92')]:
    tx(x,145.6,3.02,h,muted,True);tx(x,137.5,4.38,t,green,True)
para(13,123,'第一步先对孔。第 4、5 页只选一页使用',[
'你实拍的移远扩展板，四个孔都在主板四角。先用第 4 页核对。只有孔在两侧凸出的窄边上，才用第 5 页。',
'两版都要先打印并对实物。后板安装槽按图估算，有调节余量。两块板之间的排线、天线弯头请用实物试一下。'])
para(13,98,'从入口往里看',[
'相机通过隔板 B 对着栖杆，USB 口向下。按 XIAO ESP32S3 Sense 带摄像头外形 21 × 17.8 × 15 留位。',
'后壁装 UniKnect 套件的 EC200U 扩展板，拆下 STM32 底板和显示屏。天线端朝左，电源和 J401 朝右。',
'电池按实测 71.5 × 47.5 × 19.7 竖放。窄边落底，绑带从底板穿过。电池离相机压板螺钉约 3.75。'])
para(13,67.2,'加工前拿实物试三件事',[
'把小鸟照片放到镜头前约 150，确认焦点和构图。装上透明片后再看一次，检查反光和暗角。',
'两块板都插好线，确认排针不碰后板，电源插头能穿过右壁。外形尺寸未计入伸出的插头、天线和螺钉。',
'电池标称 5 V，公头是 DC 5.5 × 2.5。核实插座内针、极性和两板供电需求。这里没有验证能否共用一块电池。'])
box(13,22,184,17,'#FFF1DB')
tx(17,32.5,3.4,'定位为遮雨处的小型野鸟观察原型。',orange,True)
tx(17,25.8,3.27,'两侧有大开口，不能直接淋雨。板件需粘合并有平整支撑。所有检查均为数字装配，未实物试切。',ink)
c.showPage()
header(2,'加工指南     /     认件','四张亚克力怎么切')
tx(13,258.2,3.3,'每张选 SVG 或 DXF 其中一个文件，保持原尺寸。先切内孔，再切外形。字母仅用于认件。',muted)
for i,(sheet,(x,y)) in enumerate(zip(sheets,[(13,191),(107,191),(13,111),(107,111)])):
    g=.298
    tx(x,y+61.8,3.52,names[i],green,True)
    box(x,y,300*g,200*g,'#E9F0EF')
    for k,p in sheet.items():
        sh,u,v=tile(k,p)
        ox,oy,_,_=bbox(sh)
        panel(sh,x+(u-ox)*g,y+(v-oy)*g,g,parts[k]['color'],.14)
        w,h=size(sh)
        ax,ay={'L':(68,53),'B':(68,46),'C':(68,65),'A':(70,74),'D':(24,19),'E':(24,19),'M':(29,27),'N':(29,27),'H':(17,43),'I':(45,43),'P':(16,7.8)}.get(k,(w/2,h/2))
        px,py=x+(u+ax)*g,y+(v+ay)*g
        sm=k[0] in 'UVPQSTY'
        fill(white);c.circle(px,py,1.67 if sm else 2.55,stroke=0,fill=1)
        tx(px,py-(.81 if sm else 1.01),2.1 if sm else 2.8,k,ink,True,True)
    if i==2:
        for sh,xx in [(ga,24),(gb,54)]:
            panel(sh,x+xx*g,y+162.5*g,g,'#FFD799',.115)
    t=['A 底板，J、W、K 相机件，Q、S 门柱','F 左屋面，D、T 左舱壁，M 栖杆座，U 底筋，P 饰片','G 右屋面，E、Y 右舱壁，N 栖杆座，V 底筋','C 铜柱背板，B 相机隔板，L 门楣，H、I 檐板'][i]
    tx(x,y-5.1,2.93,t,ink,m=91)
box(13,63,184,32,pale)
tx(17,87.2,3.83,'想先试松紧，可以用第 03 张检修窗里的余料',green,True)
for i,t in enumerate(['橙色为试片示意。把 test 中的试片放到 E 的窗口正中。两块试片一起占 56 × 20，窗口为 70 × 33。','先只切试片，板材别挪动，取出试插后再切正式图。若软件会自动居中，请改用同批边角料试切。','成品槽宽按 2.15 设计，未预加切缝补偿。核对比例时可以量底板 A，应为 286 × 148。']):
    tx(17,80.7-i*6.12,3.16,t,ink,m=176)
para(13,54,'第 04 张只切一份',[
'默认用 04-Corners。只有你的扩展板带侧耳，才换用 04-SideTabs。两套图只有背板 C 的四个长孔位置不同。',
'如果需要修改孔距，用 Adjust-04.html 导出第 04 张。四张图请用同一版本，别混用旧版。'])
tx(13,30.4,3.3,'配色只用来帮助认件。第 01 张的镜头保护片 W 需透明，用不透明板时请另配透明余料。',muted,True)
tx(13,23,3.18,'图中各板长边均为 300，短边为 200。默认排版切线距板边至少 4.5，相邻零件间距至少 4。',green,True)
c.showPage()
header(3,'装配指南     /     安装顺序','铜柱怎么装，电池怎么换')
tx(13,256,3.22,'下图从设备舱侧面看。后板 C 的内外各一片大垫片，让铜柱和螺钉跨过调节槽。示意图不按比例。',muted)
box(13,216.5,184,33,pale)
for x,w,col in [(23,6,slate),(29,2,'#B4CCCF'),(31,6,green),(37,34,'#D29238'),(71,4,'#92ABA9'),(75,7,'#63A88A'),(82,4,'#92ABA9'),(86,6,slate)]:
    height={23:8,29:12,31:24,37:9,71:20,75:24,82:20,86:8}[x];box(x,233-height/2,w,height,col)
line(24,233,48,233,slate,1.3);line(62,233,91,233,slate,1.3)
tx(34,218.7,2.61,'电路板',ink,True,True);tx(54,224.8,2.8,'M3 × 12',ink,True,True);tx(78.5,218.7,2.61,'后板 C',ink,True,True)
for j,t in enumerate(['四根 M3 × 12 双内牙铜柱，内外共 8 片大垫片。','大垫片外径 14、孔径 3.4、厚 1。','电路板侧先试 M3 × 6，背板外侧先试 M3 × 8。','若为单头铜柱，外牙端加垫片和螺母固定。']):
    tx(100,242.5-j*6.15,3.08,t,m=94)
para(13,207.5,'01    先装裸板，确认接口和铜柱',[
'四颗螺钉先别锁紧。扩展板元件面朝相机，调好左右插口，再对角轻锁。排针背面按伸出 10 估算，余量约 3。',
'电路板一侧配小绝缘垫，避开元件和焊点。核对螺纹有效深度，防止两端顶死。铜柱带外牙时要另核对外牙长度。'])
para(13,183,'02    固定相机，试拍后再上胶',[
'从鸟这一侧向内依次是 J 镜头圈、W 透明片和 B 隔板。两根 20 mm 双内牙隔柱撑住 K，孔距 38。',
'前面先试两颗 M3 × 10 圆头，背面两颗 M3 × 6 低头，后凸不超过 2.4。用软垫托板边，不压排线或芯片。'])
para(13,159,'03    试拼底座和墙面',[
'A 的绑带槽朝后。底筋左 U、右 V，1 在前、2 在后。竖粘在板底，左右中心距 100，前后各退 6。',
'D 拼 T，E 拼 Y，拼条靠 B。Q、S 插在最前面，后接 M、N。门楣 L 贴两柱前端，尖顶和 B、C 等高。',
'在 M、N 间装 Ø14 × 126 圆木杆。先钻导孔，外侧各用一颗 Ø3.5 × 16 圆头木螺钉配垫片，磨平毛刺。'])
para(13,129,'04    让整个屋顶都能拿下来',[
'F 在左，长出的 2 mm 盖住 G 的端面，拼成直角。屋面超出前门楣 8，超出后板 6。P 贴在 H 外侧。',
'用 0.35 厚的隔片给 H、I 定位，内面相距 272.7。只把它们粘在屋顶内侧。试装后抽出隔片。',
'用四套 M3 × 10 螺钉、螺母和软垫圈连接前后檐，内侧预固定螺母。鸟能接触的一侧不要露出尖端。'])
c.drawImage('Perch4G-Roof.png',13,25,73,73)
tx(92,92,4.1,'05    取出电池',green,True)
for j,t in enumerate(['电池长边横放，窄边朝下。下垫 2 mm 软垫，','用两条 8 至 10 mm 宽软带固定，不要挤压电芯。','电源线从右壁下方引出，孔边加护套。','','拆下屋顶，断开插头，松开软带，先理开线材。','将电池竖直提起，碰到压板或导线就先挪开。','','在装配模型里把 roofLift 从 0 改为 160 mm，','就能看见左图的开盖状态。']):
    tx(92,83-j*6.55,3.32,t,m=105)
c.showPage()

for alt in [False,True]:
    page=5 if alt else 4
    tag='04-SideTabs' if alt else '04-Corners'
    title='备选纸样    /    侧耳孔版' if alt else '优先核对    /    四角孔版'
    header(page,'1 : 1    /    A4    /    '+tag,title)
    tx(13,257,3.35,'选纸张实际大小或 100%，关闭适应页面。先量下方 100 mm 校准线，再把断电的板子对上去。',ink)
    tx(13,249.6,3.35,'从舱内看后板，元件面朝你。让三只天线座朝左，电源口朝右。纸样只用来核孔。',green,True)
    x,y=105,56
    sh=backplate(80,79,5) if alt else backplate()
    panel(sh,x,y,1,lw=.235)
    w=84 if alt else 74
    pen(green,.32);c.setDash(2,1.15);c.rect(x-50,y+72-w/2,100,w,fill=0,stroke=1);c.setDash()
    if alt:
        for z in (35,109):
            pen(muted,.18);c.setDash(1,.8);c.line(x-50,y+z,x+50,y+z);c.setDash()
    for s in sh:
        if s['kind']!='slot':continue
        px=x+s['x'];py=y+s['y']
        line(px-2.6,py,px+2.6,py,orange);line(px,py-2.6,px,py+2.6,orange)
        pen(muted,.16);c.setDash(1,.7);c.circle(px,py,7,fill=0,stroke=1);c.setDash()
    tx(105,211.6,3.45,'屋脊朝上',green,True,True)
    tx(105,187.5,3.62,'天线端在左    ·    供电端在右',ink,True,True)
    tx(105,148,3.9,'侧耳版  /  孔位估算' if alt else '四角孔版  /  孔位估算',orange,True,True)
    tx(105,136.8,5.65,'80 × 79' if alt else '94 × 66',ink,True,True)
    tx(105,128.5,3.2,'横向中心距 × 纵向中心距',muted,False,True)
    tx(105,118,3.35,'4 个长孔 10 × 7   /   M3',ink,True,True)
    tx(105,110,3.1,'十字为槽中心，虚线圆为垫片范围。',muted,False,True)
    tx(105,72.8,3.17,'侧耳孔中心整体向右偏 5，注意方向。' if alt else '四角孔靠近板角，天线座朝左。',green,True,True)
    tx(105,65.3,3.08,'检查四根螺钉能否同时穿过，垫片和铜柱不得压到元件。',ink,False,True)
    tx(13,46.5,3.26,'绿色虚框仅示意板边。若孔位对不上，先别切第 4 张。请按实测孔位改后板，再做一次纸样。',orange,True)
    label='参照移远官方 GitHub 的 QADP V1.1 顶层丝印图，点击查看原图。' if alt else '参照移远官方 GitHub 的 UniKnect Gen1 Pro 硬件指导图 2，点击查看原图。'
    tx(13,38.9,3.15,label,green)
    url='https://github.com/quectel-develop/uniknect-micropython/blob/8f8a66f20c29fc6b376bcefd91486bd30d8a9a3d/docs/schematics/QADP-EC200UCNAA-Arduino%20V1.1%20top%20Silkscreen.pdf' if alt else 'https://github.com/quectel-develop/uniknect-micropython/blob/8f8a66f20c29fc6b376bcefd91486bd30d8a9a3d/docs/Quectel_UniKnect_Gen1_Pro_%E7%A1%AC%E4%BB%B6%E6%8C%87%E5%AF%BC_V1.0_Preliminary_20260321.pdf'
    c.linkURL(url,(13,37,185,43),relative=1,thickness=0)
    for i in range(11):
        X=13+i*10;line(X,24,X,30 if i%5==0 else 27,ink,.22)
    line(13,24,113,24,ink,.27)
    tx(118,24,3.3,'校准线应为 100 mm',green,True)
    c.showPage()
c.save()
doc=fitz.open(pdf);assert len(doc)==5
for i,p in enumerate(doc):
    assert 'LASERBOX' in p.get_text() and '\ufffd' not in p.get_text()
    if i>=3:
        ds=p.get_drawings()
        assert any(abs(d['rect'].width/mm-100)<.001 and d['rect'].height<.001 for d in ds)
        assert any(abs(d['rect'].width/mm-136)<.001 and abs(d['rect'].height/mm-183.85)<.001 for d in ds)
        slots=sorted((round((d['rect'].x0+d['rect'].x1)/2/mm,2),round((d['rect'].y0+d['rect'].y1)/2/mm,2)) for d in ds if abs(d['rect'].width/mm-10)<.01 and abs(d['rect'].height/mm-7)<.01)
        target=[(58,136),(58,202),(152,136),(152,202)] if i==3 else [(70,129.5),(70,208.5),(150,129.5),(150,208.5)]
        assert slots==target,(slots,target)
        print(i+1,slots,len(p.get_links()))
print('PDF verified')
