"""Regenerate the two SVG diagrams for the report and the 28 December update."""

from pathlib import Path
from html import escape as E

FIGURES = Path(__file__).resolve().parents[1] / "docs" / "figures"

F="font-family=\"'DejaVu Sans', 'Ubuntu Sans', 'Liberation Sans', sans-serif\""
DK,BL,GR,TX='#334155','#1d4ed8','#475569','#1e293b'
class S:
    def __init__(s,w,h): s.w,s.h,s.o=w,h,[]
    def t(s,x,y,v,z=10.8,b=0,c=GR,a='middle',i=0): s.o.append(f'<text x="{x:g}" y="{y:g}" {F} font-size="{z}" font-weight="{700 if b else 400}" font-style="{"italic" if i else "normal"}" fill="{c}" text-anchor="{a}">{E(v)}</text>')
    def lines(s,x,y,ls,blue,z,sub):
        hs=[z+3.2]+[sub+3.6]*(len(ls)-1); top=y-sum(hs)/2
        for k,(l,h) in enumerate(zip(ls,hs)):
            s.t(x,top+h-3.4,l,z if k==0 else sub,k==0,(BL if blue else TX) if k==0 else (TX if blue else GR)); top+=h
    def box(s,x,y,w,h,*ls,blue=0,pill=0,z=11.8,sub=10.4):
        s.o.append(f'<rect x="{x-w/2:g}" y="{y-h/2:g}" width="{w}" height="{h}" rx="{h/2 if pill else 3}" fill="{"#eff6ff" if blue else "#f8fafc" if pill else "#ffffff"}" stroke="{BL if blue else DK}" stroke-width="{1.5 if blue else 1.2}"/>'); s.lines(x,y,ls,blue,z,sub)
    def cyl(s,x,y,w,h,*ls,z=11.8,sub=10.4):
        r=7.5;l,R,t,b=x-w/2,x+w/2,y-h/2+r,y+h/2-r
        s.o.append(f'<path d="M {l:g} {t:g} V {b:g} A {w/2:g} {r} 0 0 0 {R:g} {b:g} V {t:g} Z" fill="#f8fafc" stroke="{DK}" stroke-width="1.2"/><ellipse cx="{x:g}" cy="{t:g}" rx="{w/2:g}" ry="{r}" fill="#ffffff" stroke="{DK}" stroke-width="1.2"/>'); s.lines(x,y+r*.8,ls,0,z,sub)
    def dia(s,x,y,w,h,*ls,z=11.2,sub=10):
        s.o.append(f'<polygon points="{x:g},{y-h/2:g} {x+w/2:g},{y:g} {x:g},{y+h/2:g} {x-w/2:g},{y:g}" fill="#ffffff" stroke="{DK}" stroke-width="1.25"/>')
        hs=[13.6 if l[0]=='*' else 12.6 for l in ls]; top=y-sum(hs)/2
        for l,q in zip(ls,hs): s.t(x,top+q-3.2,l.lstrip('*'),z if l[0]=='*' else sub,l[0]=='*',TX if l[0]=='*' else GR); top+=q
    def p(s,*pts,arrow=1,blue=0,dash=0,both=0):
        d='M '+' L '.join(f'{a:g} {b:g}' for a,b in pts); m='url(#arr-accent)' if blue else 'url(#arr-dark)'
        s.o.append(f'<path d="{d}" fill="none" stroke="{BL if blue else DK}" stroke-width="{1.6 if blue else 1.15}" stroke-linejoin="round"'+(' stroke-dasharray="4,3"' if dash else '')+(f' marker-end="{m}"' if arrow else '')+(f' marker-start="{m}"' if both else '')+'/>')
    def dot(s,x,y): s.o.append(f'<circle cx="{x:g}" cy="{y:g}" r="2.8" fill="{DK}"/>')
    def save(s,f):
        mk=lambda i,c:f'<marker id="{i}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 1 1.8 L 9 5 L 1 8.2 z" fill="{c}"/></marker>'
        f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s.w} {s.h}" width="{s.w}" height="{s.h}">\n<defs>{mk("arr-dark",DK)}{mk("arr-accent",BL)}</defs>\n<rect width="{s.w}" height="{s.h}" fill="#ffffff"/>\n'+'\n'.join(s.o)+'\n</svg>\n')
G=2
# ---------- kien truc
W,H=970,520; s=S(W,H); C=[140,328,516,704,892]; R=[92,238,384]; bw,bh=148,88; h2=bw/2
for x in (234,422,798): s.o.append(f'<line x1="{x}" y1="12" x2="{x}" y2="440" stroke="#cbd5e1" stroke-dasharray="3,3"/>')
for y in (165,311): s.o.append(f'<line x1="12" y1="{y}" x2="{W-4}" y2="{y}" stroke="#cbd5e1" stroke-width="0.9"/>')
for x,v in ((140,'1. Phát triển'),(328,'2. CI/CD & kiểm tra'),(610,'3. Vận hành hằng đêm'),(892,'4. Người dùng')): s.t(x,26,v,12.4,1,TX)
for y,v in zip(R,('CODE','MODEL','DATA')): s.t(32,y+4,v,11,1,GR)
s.box(C[0],R[0],bw,bh,'Dev Workbench','notebook · thử nghiệm','MLflow Dev riêng','mọi thay đổi qua PR')
s.box(C[1],R[0],bw,bh,'CI/CD & Container','kiểm thử · quét lỗ hổng','image theo commit','tự triển khai lên AWS')
s.box(C[2],R[0],bw,bh,'Lịch chạy 20:00','Prefect tại máy','EventBridge trên AWS','mỗi lúc một lượt',blue=1)
s.box(C[3],R[0],bw,bh,'FastAPI','API chỉ đọc','dự báo · chỉ số','Prometheus thu thập')
s.box(C[4],R[0],bw,bh,'Trang dự báo','Streamlit','nhân viên xem số túi,','khoảng, sai số gần đây')
s.box(C[0],R[1],bw,bh,'Cấu hình (YAML)','7 mô hình & cột','ngưỡng, nhịp học lại','trạng thái: đã duyệt')
s.box(C[1],R[1],bw,bh,'Kiểm tra cấu hình','mỗi con số có căn cứ','khớp với nghiên cứu','sai thì không phát hành')
s.box(C[2],R[1],bw,104,'Vòng chạy đêm','kiểm tra số liệu · chấm','cảnh báo · so 7 mô hình','shadow · học lại 90 ngày','dự báo + chỉnh khoảng',blue=1)
s.cyl(C[3],R[1],bw,bh,'Kho mô hình','MLflow Production','phiên bản · hồ sơ')
s.box(C[4],R[1],bw,bh,'Grafana','kỹ sư theo dõi','sai số · cảnh báo','từng đêm chạy')
s.box(C[0],R[2],bw,bh,'Nguồn dữ liệu','Zenodo (công khai)','nhu cầu tiểu cầu','thời tiết · ngày lễ')
s.cyl(C[1],R[2],bw,bh,'DVC + R2','dữ liệu theo phiên bản','(ngoài Git / image)')
s.box(C[2],R[2],bw,bh,'Nhận & tạo biến','lưu phiên bản từng đêm','chống rò rỉ tương lai','bỏ ngày điền khi học')
s.cyl(C[3],R[2],bw,bh,'Kho vận hành','SQLite · PostgreSQL','dự báo · quyết định')
s.box(C[4],R[2],bw,bh,'Trang nhập số liệu','nhân viên nhập, sửa,','xác nhận số bất thường','chỉ ở bản tại máy')
def hr(a,b,y,l,**k):
    s.p((C[a]+h2,y),(C[b]-h2-G,y),**k); s.t((C[a]+C[b])/2,y-6,l,10)
hr(0,1,R[0],'PR'); hr(1,2,R[0],'deploy'); hr(3,4,R[0]-14,''); hr(0,1,R[1],'spec'); hr(1,2,R[1],'spec'); hr(0,1,R[2],'DVC'); hr(1,2,R[2],'pull')
hr(2,3,R[1]-14,'ghi'); s.p((C[3]-h2,R[1]+14),(C[2]+h2+G,R[1]+14)); s.t((C[2]+C[3])/2,R[1]+27,'đọc',10)
s.p((C[0],R[0]+44),(C[0],R[1]-44-G)); s.t(C[0]+7,159,'chốt cấu hình',10,a='start')
s.p((C[0],R[2]-44),(C[0],R[1]+44+G)); s.t(C[0]+7,305,'backtest',10,a='start')
s.p((C[2],R[0]+44),(C[2],R[1]-52-G),blue=1); s.t(C[2]+8,159,'chạy mỗi đêm',10.6,1,BL,'start')
s.p((C[2]-26,R[2]-44),(C[2]-26,R[1]+52+G)); s.t(C[2]-33,306,'biến',10,a='end')
s.p((C[2]+36,R[1]+52),(C[2]+36,322),(C[3]-34,322),(C[3]-34,R[2]-44+G)); s.t((C[2]+C[3])/2,306,'ghi / đọc',10)
s.p((C[3]+34,R[2]-44+3),(C[3]+34,R[1]+44+G),dash=1); s.t(C[3]+41,306,'đồng bộ',10,a='start')
X=798
s.p((C[3]+h2,R[2]),(X,R[2]),(X,R[0]+14),(C[3]+h2+G,R[0]+14)); s.p((X,R[1]),(C[4]-h2-G,R[1])); s.dot(X,R[1])
s.p((C[4],R[2]+44),(C[4],450),(C[2],450),(C[2],R[2]+44+G)); s.t((C[2]+C[4])/2,445,'số mới · số đã sửa hoặc xác nhận',10)
s.t(14,488,'Nét liền: luồng thực thi / dữ liệu chính   ·   Nét đứt: đồng bộ MLflow sau khi ghi kho vận hành   ·   Vùng xanh: vòng chạy đêm trung tâm',10.4,a='start')
s.t(14,505,'Tại máy: SQLite, Prefect.   Trên AWS: PostgreSQL, EventBridge, sao lưu lên S3, báo lỗi qua email.',10.4,a='start')
s.save(FIGURES / '2026-12-28-fig-mlops-architecture.svg')
# ---------- vong dem
W=800; s=S(W,1080); A,B,D=146,392,624; dw,dh=212,80; bw=196; cw=196; r1,r2=742,764
y=32; s.box(A,y,236,36,'Bắt đầu · 20:00 mỗi tối',pill=1)
y1=92; s.p((A,50),(A,y1-28-G)); s.box(A,y1,236,56,'Nhận & kiểm tra số liệu','lưu phiên bản · ngày mới, trễ, vừa sửa','thiếu ngày · bằng 0 · quá cao / thấp')
y2=180; s.p((A,y1+28),(A,y2-dh/2-G)); s.dia(A,y2,dw,dh,'*Số liệu ổn?')
s.p((A+dw/2,y2),(B-bw/2-G,y2)); s.t((A+dw/2+B-bw/2)/2,y2-6,'Không',10.4); s.box(B,y2,bw,48,'Dừng · hỏi nhân viên','sửa, xác nhận hoặc ghi “chưa biết”',sub=9.8)
s.p((B,y2-24),(B,y1),(A+118+G,y1)); s.t((A+118+B)/2+8,y1-6,'chạy lại cùng đêm',10.4)
s.t(B+112,y2-6,'Chưa phát hành dự báo mới',10.4,a='start',i=1); s.t(B+112,y2+9,'khi số liệu chưa được xử lý.',10.4,a='start',i=1)
y3=270; s.p((A,y2+dh/2),(A,y3-26-G)); s.t(A-9,y2+dh/2+15,'Có',10.4,a='end'); s.box(A,y3,236,52,'Chấm kết quả hôm qua & giám sát','đếm ngày vượt mức cao trong 28 ngày')
s.t(A+134,y3-3,'Bỏ qua nếu hôm qua thiếu số thật hoặc chưa có dự báo.',10.4,a='start',i=1)
T=210
def out(yy,a,b,sa=(),sb=()):
    x=B+dw/2; m=(x+D-cw/2)/2-3
    s.p((x,yy),(m,yy),arrow=0); s.p((m,yy),(m,yy-25),(D-cw/2-G,yy-25)); s.p((m,yy),(m,yy+25),(D-cw/2-G,yy+25))
    s.box(D,yy-25,cw,40,a,*sa,blue=1,z=11.2,sub=9.8); s.box(D,yy+25,cw,40,b,*sb,z=11.2,sub=9.8)
    s.t(m-3,yy-31,'Có',10.2,c=BL,a='end'); s.t(m-3,yy+38,'Không',10.2,a='end')
    s.p((D+cw/2,yy-25),(r1,yy-25),(r1,yy+62),(A,yy+62),arrow=0); s.p((D+cw/2,yy+25),(r1,yy+25),arrow=0); s.dot(A,yy+62)
def mod(y0,q,first=1,end=None):
    s.dia(A,y0,dw,dh,*q); s.p((A,y0+dh/2),(A,(end or y0+T-dh/2)-G)); s.t(A-9,y0+dh/2+15,'Không',10.4,a='end')
    s.p((A+dw/2,y0),(B-(dw/2 if first==0 else bw/2)-G,y0)); s.t((A+dw/2+B-(dw/2 if first==0 else bw/2))/2,y0-6,'Có',10.4)
m1=376
s.p((A,y3+26),(A,m1-dh/2-G))
mod(m1,('*Đang chạy','*shadow?'),0); s.dia(B,m1,dw,dh,'*Đủ 28 ngày','*có số thật?')
s.p((B+dw/2,m1),(D-cw/2-G,m1)); s.t(D-cw/2-6,m1-9,'Chưa',10.2,a='end'); s.box(D,m1,cw,44,'Giữ shadow chạy tiếp','bỏ qua bước so mô hình',z=11.2,sub=9.8)
s.p((B,m1+dh/2),(B,m1+92-dh/2-G)); s.t(B+8,m1+49,'Đủ',10.2,a='start')
s.dia(B,m1+92,dw,dh,'*Pinball thấp hơn','*champion?'); out(m1+92,'Promote · Thay champion','Reject · Giữ champion',(),('hòa cũng giữ',))
m2=m1+T; mod(m2,('*Cảnh báo mở?','từ 7/28 ngày vượt,','cách lần so ≥ 28 ngày'))
s.box(B,m2,bw,48,'So bảy mô hình','pinball trên 28 ngày gần nhất'); s.p((B,m2+24),(B,m2+92-dh/2-G)); s.dia(B,m2+92,dw,dh,'*Có mô hình','*tốt hơn?'); out(m2+92,'Mở shadow 28 ngày','Giữ champion',('lưu MLflow',),('xét lại sau 28 ngày',))
s.p((D+cw/2,m1),(r2,m1),(r2,m2+154),(r1,m2+154),arrow=0,dash=1)
m3=m2+T; mod(m3,('*Đến lịch','*học lại?','mỗi 90 ngày'),end=m3+T+10-26)
s.box(B,m3,bw,48,'Học lại mô hình','champion và bản đang shadow'); s.p((B,m3+24),(B,m3+92-dh/2-G)); s.dia(B,m3+92,dw,dh,'*Lệch bản cũ','*≤ 2,6 túi?','trên 28 ngày'); out(m3+92,'Dùng bản mới','Giữ bản đang dùng',('lưu MLflow',))
e=m3+T+10; s.box(A,e,236,52,'Tạo dự báo ngày mai','Q10 · Q50 · Q90 + chỉnh khoảng','(champion và shadow)')
s.p((A+118,e),(B-bw/2+20-G,e)); s.box((B-bw/2+20+D+cw/2)/2,e,D+cw/2-(B-bw/2+20),52,'Ghi kho vận hành trước → đồng bộ MLflow sau','kho vận hành là nguồn chính · lỗi đồng bộ sẽ bù đêm sau')
cx=(B-bw/2+20+D+cw/2)/2; s.p((cx,e+26),(cx,e+54-G)); s.box(cx,e+72,320,36,'Hoàn tất · API, trang dự báo, Grafana cập nhật',pill=1,z=11.2)
s.h=int(e+100); s.save(FIGURES / '2026-12-28-fig-daily-decision-tree.svg')
