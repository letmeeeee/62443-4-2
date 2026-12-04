from pathlib import Path
from xml.dom import minidom as D
import zipfile,json,hashlib
p=Path('docs/输入材料G2_LC(EM1000)/G2项目代码静态分析报告.docx');w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
with zipfile.ZipFile(p) as z:items=[(i,z.read(i.filename)) for i in z.infolist()]
d=D.parseString(dict((i.filename,b) for i,b in items)['word/document.xml'])
for t in d.getElementsByTagNameNS(w,'t'):
 if t.firstChild:t.firstChild.data=t.firstChild.data.replace('工具库模型误报','工具误报')
for tr in d.getElementsByTagNameNS(w,'tr'):
 pr=tr.getElementsByTagNameNS(w,'trPr')[0]
 pr.appendChild(d.createElementNS(w,'w:cantSplit'))
 if pr.getElementsByTagNameNS(w,'tblHeader'):
  for para in tr.getElementsByTagNameNS(w,'p'):
   para.getElementsByTagNameNS(w,'pPr')[0].appendChild(d.createElementNS(w,'w:keepNext'))
for table in d.getElementsByTagNameNS(w,'tbl'):
 grid=table.getElementsByTagNameNS(w,'gridCol')
 if len(grid)==5 and grid[0].getAttribute('w:w')=='500':
  widths=[600,1750,2450,800,3760]
  for g,value in zip(grid,widths):g.setAttribute('w:w',str(value))
  for row in table.getElementsByTagNameNS(w,'tr'):
   for tc,value in zip(row.getElementsByTagNameNS(w,'tcW'),widths):tc.setAttribute('w:w',str(value))
with zipfile.ZipFile(p.with_suffix('.tmp'),'w') as z:
 for i,b in items:z.writestr(i,d.toxml(encoding='UTF-8') if i.filename=='word/document.xml' else b)
p.with_suffix('.tmp').replace(p)
r=Path('docs/LC4-1文档修订记录/2026-12-03/Cppcheck问题修复/复扫结果/report_checks.json');v=json.loads(r.read_text());v['report_sha256']=hashlib.sha256(p.read_bytes()).hexdigest();r.write_text(json.dumps(v,ensure_ascii=False,indent=2))
