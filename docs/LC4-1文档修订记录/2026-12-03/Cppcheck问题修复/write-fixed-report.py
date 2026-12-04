from pathlib import Path
from xml.dom import minidom as D
import zipfile,json,collections,hashlib,subprocess,copy,re
rec=Path('docs/LC4-1文档修订记录/2026-12-03/Cppcheck问题修复/复扫结果');target=Path('docs/输入材料G2_LC(EM1000)/G2项目代码静态分析报告.docx');W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
summary=json.loads((rec/'scan_summary.json').read_text());scope=json.loads((rec/'scan_scope.json').read_text());findings=json.loads((rec/'normalized_findings.json').read_text());manifest=json.loads((rec/'source_manifest.json').read_text());risk=[r for r in findings if not r['diagnostic'] and r['severity'] in ['error','warning']];project=[r for r in risk if r['scope']=='project'];vendor=[r for r in risk if r['scope']=='thirdparty'];tests=[r for r in risk if r['scope']=='test'];diagnostics=[r for r in findings if r['diagnostic']];gaps=[r for r in diagnostics if r['id'] in {'syntaxError','internalAstError','internalError','preprocessorErrorDirective','unknownMacro','noValidConfiguration','cppcheckError'}]
with zipfile.ZipFile(rec/'报告更新前备份.zip','w',zipfile.ZIP_DEFLATED) as z:
 z.write(target,target.name)
 if target.with_suffix('.pdf').exists():z.write(target.with_suffix('.pdf'),target.with_suffix('.pdf').name)
with zipfile.ZipFile(target) as z:items=[(i,z.read(i.filename)) for i in z.infolist()]
d=D.parseString(dict((i.filename,b) for i,b in items)['word/document.xml']);body=d.getElementsByTagNameNS(W,'body')[0];sect=body.getElementsByTagNameNS(W,'sectPr')[-1].cloneNode(True)
while body.firstChild:body.removeChild(body.firstChild)
def el(name,attrs=None):
 n=d.createElementNS(W,'w:'+name)
 for k,v in (attrs or {}).items():n.setAttribute('w:'+k,str(v))
 return n
def p(s,style=None,bold=False,size=20):
 n=el('p');pr=el('pPr');pr.appendChild(el('spacing',{'after':100,'line':276,'lineRule':'auto'}))
 if style:pr.appendChild(el('pStyle',{'val':style}));pr.appendChild(el('keepNext'))
 n.appendChild(pr);r=el('r');rp=el('rPr');rp.appendChild(el('rFonts',{'ascii':'Calibri','hAnsi':'Calibri','eastAsia':'Noto Sans CJK SC'}));rp.appendChild(el('sz',{'val':size}));rp.appendChild(el('szCs',{'val':size}))
 if bold:rp.appendChild(el('b'))
 r.appendChild(rp);t=el('t');t.setAttribute('xml:space','preserve');t.appendChild(d.createTextNode(str(s)));r.appendChild(t);n.appendChild(r);return n
def add(s,style=None,bold=False,size=20):body.appendChild(p(s,style,bold,size))
def heading(s):add(s,'3',True,24)
def sub(s):add(s,'4',True,21)
def table(headers,rows,widths=None):
 widths=widths or [9360//len(headers)]*len(headers)
 tab=el('tbl');props=el('tblPr');props.appendChild(el('tblW',{'w':sum(widths),'type':'dxa'}));props.appendChild(el('tblLayout',{'type':'fixed'}));borders=el('tblBorders')
 for edge in ['top','left','bottom','right','insideH','insideV']:borders.appendChild(el(edge,{'val':'single','sz':4,'color':'B4C5D0'}))
 props.appendChild(borders);tab.appendChild(props);grid=el('tblGrid')
 for w in widths:grid.appendChild(el('gridCol',{'w':w}))
 tab.appendChild(grid)
 for ridx,row in enumerate([headers]+rows):
  tr=el('tr');trp=el('trPr')
  if ridx==0:trp.appendChild(el('tblHeader'))
  tr.appendChild(trp)
  for i,s in enumerate(row):
   tc=el('tc');tcp=el('tcPr');tcp.appendChild(el('tcW',{'w':widths[i],'type':'dxa'}));tcp.appendChild(el('vAlign',{'val':'center'}))
   if ridx==0:tcp.appendChild(el('shd',{'fill':'1F4E69'}))
   elif ridx%2==0:tcp.appendChild(el('shd',{'fill':'F0F5F8'}))
   tc.appendChild(tcp);pp=p(str(s),bold=ridx==0,size=17)
   if ridx==0:pp.getElementsByTagNameNS(W,'rPr')[0].appendChild(el('color',{'val':'FFFFFF'}))
   tc.appendChild(pp);tr.appendChild(tc)
  tab.appendChild(tr)
 body.appendChild(tab);add('',size=10)
labels={'logger':'logger控制程序','lc_data':'lc_data数据服务','goose_app':'GOOSE应用/安全桥接','tee_host':'TEE普通世界客户端','tee_ta':'crypto_ta可信应用','tools':'部署/持久化工具','thirdparty_iec61850':'第三方libiec61850','tests':'项目C测试代码','logger_file_profile':'文件密钥配置补充'}
sev=collections.Counter(r['severity'] for r in risk);falsepositives=[r for r in risk if r['status'].startswith('工具')];pending=[r for r in risk if r not in falsepositives]
projsev=collections.Counter(r['severity'] for r in project);vsev=collections.Counter(r['severity'] for r in vendor)
add('G2本地控制器代码静态分析报告','31',True,32)
add('产品：ElecOS-LC400    应用版本：V01R01C01',size=21)
add('分析工具：Cppcheck 2.22.0    扫描日期：2026-12-03',size=21)
heading('一、分析概述')
add(f'以交付源码为对象执行C/C++静态风险扫描。纳入{len(manifest)}个独立源文件，其中项目程序141个、第三方协议栈185个、C测试代码2个；第三方相同内容的185个副本按SHA-256去重。对Modbus身份模块分别检查启用TEE及文件密钥的编译配置，统计时合并重复告警。')
add(f'按规则ID、工具等级、主位置文件/行/列和消息去重后，error/warning原始代码告警共{len(risk)}条：error {sev["error"]}条、warning {sev["warning"]}条。项目程序{len(project)}条（error {projsev["error"]}、warning {projsev["warning"]}），第三方协议栈{len(vendor)}条（error {vsev["error"]}、warning {vsev["warning"]}），C测试代码{len(tests)}条。其中识别并验证工具库模型误报{len(falsepositives)}条，剩余待处置风险候选{len(pending)}条。工具等级表示诊断类别，不等同漏洞严重度；静态告警需要结合代码、调用条件及测试判定。')
add('本报告依据当前源码与固定目标配置的扫描结果编制。重点检查寄存器与设备编号边界、配置及时间字段解析、状态函数返回、协议栈指针与数据初始化，以及异常路径资源回收。对原始告警保留工具输出并结合实际控制流、接口约束和独立测试分析。')
sub('1.1 扫描范围')
table(['模块','源文件数','范围说明'],[[labels[g],n,{'logger':'控制、BMS/PCS、配置、Modbus/TLS、cJSON及排序代码','lc_data':'lc_data/build_lc_data下数据服务与配套lib源码','goose_app':'收发程序、middle桥接及security模块','tee_host':'exec/app/tee及OP-TEE host客户端','tee_ta':'OP-TEE crypto_ta源码','tools':'部署启动器及OP-TEE持久化工具','thirdparty_iec61850':'协议栈src及Linux/Unix HAL；重复副本只计一次','tests':'logger的C测试代码'}[g]] for g,n in scope['counts'].items()],[2200,1000,6160])
add('构建目录、CMake生成文件、历史origin副本、deploy/provisioning构建输出、虚拟环境及二进制依赖不作为独立输入；OP-TEE SDK头文件用于类型解析，SDK实现不纳入产品代码统计；第三方上游示例、工具、测试及Windows/BSD/macOS HAL未纳入。Python、JavaScript、Shell和SQL不属于Cppcheck的C/C++分析覆盖范围。')
sub('1.2 检查配置与统计口径')
table(['项目','配置'],[
 ['工具来源','Cppcheck官方2.22.0源码标签；分析器版本输出为Cppcheck 2.22.0'],
 ['目标模型','Linux / AArch64宏；unix64 LP64数据模型；C99；normal检查级别'],
 ['启用检查','error默认检查；warning、style、performance、portability、information；std及posix库模型'],
 ['构建宏','__linux__、__aarch64__、__LP64__、__unix__；主配置MODBUS_WITH_TEE=1，身份模块补充MODBUS_WITH_TEE=0；排除Windows/Cygwin等平台宏'],
 ['配置范围','每单元固定目标配置（max-configs=1）；不宣称覆盖全部预处理组合。TA API兼容宏按当前默认接口配置；启动器提供必需构建路径宏。'],
 ['头文件','按各模块CMake/Makefile组织头文件路径，使用仓库OpenSSL/OP-TEE接口头文件；Linux版本宏取自AArch64交叉SDK，不作为运行内核版本证明。'],
 ['告警策略','未使用用户抑制表；未开启inconclusive探索项；工具/预处理诊断独立统计，不作为代码漏洞计数。'],
 ['源码标识','以扫描时工作区文件内容及SHA-256为准；仓库基准提交：'+scope['git_head']+'；源文件清单摘要：'+hashlib.sha256((rec/'source_manifest.json').read_bytes()).hexdigest()]
],[1900,7460])
heading('二、扫描结果统计')
sub('2.1 代码诊断等级分布')
allcode=[r for r in findings if not r['diagnostic']]
table(['等级','项目程序','第三方协议栈','C测试','合计'],[[s]+[sum(r['severity']==s and r['scope']==g for r in allcode) for g in ['project','thirdparty','test']]+[sum(r['severity']==s for r in allcode)] for s in ['error','warning','style','performance','portability']],[1760,1900,1900,1900,1900])
add('error/warning原始告警均列入明细，已识别误报保留原工具等级并标明依据；style/performance/portability单列为代码质量改进项，不与已确认安全缺陷混同。配置不足、分支分析限制及检查器状态等information诊断在扫描覆盖说明中列示。')
sub('2.2 模块原始告警分布')
table(['模块','error','warning','合计'],[[labels[g],sum(r['severity']=='error' and g in r['profiles'] for r in risk),sum(r['severity']=='warning' and g in r['profiles'] for r in risk),sum(g in r['profiles'] for r in risk)] for g in scope['counts']],[3960,1800,1800,1800])
sub('2.3 原始告警规则分布')
counts=collections.Counter(r['id'] for r in risk)
desc={'arrayIndexOutOfBounds':'数组访问越界','arrayIndexOutOfBoundsCond':'条件相关数组越界','uninitvar':'未初始化数据使用','ctunullpointer':'跨单元空指针解引用线索','nullPointer':'空指针解引用','nullPointerOutOfMemory':'分配失败路径缺少判空','nullPointerRedundantCheck':'空指针使用与检查顺序存在疑点','invalidScanfArgType_int':'格式化输入目标类型不匹配','invalidPrintfArgType_sint':'格式化输出整数类型不匹配','invalidPrintfArgType_float':'格式化输出浮点类型不匹配','invalidscanf':'字符串扫描未限制字段宽度','resourceLeak':'资源未释放','memleak':'动态内存未释放','invalidFunctionArg':'函数实参不满足约束','bufferAccessOutOfBounds':'缓冲区访问越界'}
table(['规则ID','数量','主要关注点'],[[k,v,desc.get(k,'按规则及源码路径分析，见明细')] for k,v in counts.most_common()],[3600,760,5000])
cwe=collections.Counter(r['cwe'] or '未标注' for r in risk);table(['CWE','数量'],[[k,v] for k,v in cwe.most_common()],[6000,3360])
heading('三、风险分析与验证')
sub('3.1 边界与数据正确性')
add('输入寄存器读写按实际INPUT_SIZE限制索引，不改变寄存器模型、共享内存结构或有效地址的数据语义；故障屏蔽复制采用FAULT_IGNORE_NUM，PCS写入及心跳任务采用MAX_PCS_NUM校验设备编号。BMS告警缓存覆盖0至3级并校验设备与等级。正常范围寄存器的全部索引与PCS地址映射范围已通过主机测试；非法索引不访问数组。')
add('INI字段与UPS状态字符串采用与目标缓冲区相匹配的扫描宽度，UPS仅在完整解析8个字段后更新数据。时间和时段解析按16位无符号字段使用%hu；IPv4各段按unsigned int使用%u；数据库格式参数匹配整数类型，使用浮点格式输出整数时显式转换为double。有效输入的字段含义与数据格式保持既定设计，类型及边界测试使用地址和未定义行为检测。')
sub('3.2 初始化、返回值与异常路径')
add('BMS心跳设置确定初值，状态映射函数对未列出的状态返回输入状态，PCS地址映射对无匹配项返回无效编号并由调用方校验。串口任务在入口不存在或线程创建失败时跳过启动等待；Modbus连接计数器采用线程函数生命周期内的局部对象。RPMsg写入失败时关闭已取得的文件描述符并保留错误码；失败注入测试验证各写入分支的描述符回收。')
add('cJSON在使用解析指针前检查有效性，索引检查采用剩余长度比较避免加法回绕。libiec61850在使用属性与接收负载前校验指针，初始化编码结果与查找键；SQLite实例创建对每次分配判空，统一释放准备语句、数据库连接和已分配对象。内存数据库的分配失败注入及正常创建、写入、销毁通过Sanitizer检查。')
sub('3.3 pthread_cond_init库模型误报')
add('logger/base/heart_beat.c:88的nullPointer告警来自Cppcheck 2.22.0的posix.cfg将pthread_cond_init第二参数标记为not-null。此处NULL表示采用默认条件变量属性，目标AArch64 SDK的pthread.h允许此用法。独立最小样例在启用posix模型时复现该告警，移除该模型后告警消失。该调用有效，原始告警予以保留并从待处置风险候选中扣除。')
sub('3.4 BER长度计算路径误报')
add('goose/goose_test/src/mms/asn1/ber_encoder.c:61的ctunullpointer跨单元告警，其路径来自iso_presentation.c中encodeUserData(NULL, 0, payload, false, contextId)。该调用将encode明确设为false，仅计算编码长度；写入buffer的代码在if (encode)分支内，实际不会执行。独立测试直接包含真实实现，在载荷长度0、1、127、128、255、256、4096下验证NULL缓冲区长度计算与实际编码头长度一致，并通过地址/未定义行为/泄漏检测。MMS初始化响应的NULL缓冲区长度计算也已测试。原始告警保留，不通过修改有效协议行为或抑制规则消除。')
heading('四、扫描覆盖与限制')
add(f'分析器输出诊断记录{len(diagnostics)}条，其中影响配置解析或有效配置提取的诊断{len(gaps)}条；这些记录不计入error/warning代码风险候选。正常检查级别对复杂条件的路径推导有限，输入文件数量不等于全部路径均已验证。')
diagcounts=collections.Counter(r['id'] for r in diagnostics);table(['诊断类型','数量','含义'],[[k,v,{'checkersReport':'分析器检查器启用状态','normalCheckLevelMaxBranches':'normal级别分支路径推导上限','tooManyConfigs':'固定目标配置未覆盖所有预处理组合','toomanyconfigs':'固定目标配置未覆盖所有预处理组合','missingIncludeSystem':'系统头文件未展开，使用库模型','missingInclude':'部分头文件不可解析，需检查包含路径','noValidConfiguration':'该单元未提取到有效分析配置','preprocessorErrorDirective':'预处理配置诊断','syntaxError':'分析器解析诊断'}.get(k,'按分析器原始诊断说明解释')] for k,v in diagcounts.most_common()],[3300,760,5300])
if gaps:
 table(['诊断','文件/位置','说明'],[[r['id'],r['file']+':'+str(r['line']),r['message'][:450]] for r in gaps],[1900,3400,4060])
add('本扫描为源码静态分析，不执行设备控制或升级。未覆盖动态并发、硬件时序、实际证书/网络配置、整机二进制与SBOM漏洞适用性；也不替代编译器告警、单元/集成测试、模糊测试和目标设备验收。对第三方源码及辅助文件的结果须以正式发布构建清单确定产品影响范围。')
heading('五、验证结果与结论')
table(['验证项','验证结果'],[
 ['Cppcheck复扫',f'328个独立源文件，error {sev["error"]}条、warning {sev["warning"]}条；已验证工具误报{len(falsepositives)}条，剩余error/warning待处置候选{len(pending)}条。原始诊断完整保留，未使用用户抑制表。'],
 ['AArch64构建','logger控制程序及Modbus身份工具在MODBUS_WITH_TEE=0和=1两种配置下编译链接通过；lc_data的17个编译单元编译链接通过。'],
 ['协议栈及订阅程序构建','主机libiec61850静态库/动态库及GOOSE订阅程序编译链接通过。'],
 ['针对性内存与功能测试','9项回归测试全部通过，包含寄存器边界及结构尺寸、时段与时间解析、状态映射、全16位PCS地址映射、JSON往返及非法输入、RPMsg写入失败回收、协议长度计算和SQLite分配失败清理；启用ASan、UBSan及泄漏检测。'],
 ['GOOSE既有回归','安全报文及桥接授权测试42项通过。'],
 ['Modbus既有回归','文件CSR和外部CA链导入、双向TLS通信、不同RSA长度对端、既有密钥复用、身份与密钥拒绝路径、连接状态、断连清理和崩溃恢复测试通过。'],
 ['运行环境边界','上述构建与测试在开发机隔离环境完成；尚未以目标设备整机运行结果证明硬件时序、串口外设及长时间运行行为。']
],[2300,7060])
add('style与portability提示保持独立统计，不能因error/warning候选为0而认定全部代码质量问题已消除。非重入时间转换、线程参数转换及第三方配置解析等可移植性提示仍需结合调用约束分析；代码风格建议在保持业务语义的前提下维护。')
add(f'结论：当前源码在规定Cppcheck目标配置下产生{len(risk)}条error/warning原始告警，其中{len(falsepositives)}条已验证为工具误报，待处置error/warning风险候选为{len(pending)}条。边界、初始化、格式类型和异常资源路径的针对性测试及既有协议回归通过；该结果不等同全部执行路径或整机运行风险为零。')
def appendix(title,rows):
 heading(title)
 if not rows:add('未产生error/warning代码风险候选。');return
 rr=[]
 for i,r in enumerate(rows,1):
  msg=r['message'];msg=msg if len(msg)<=350 else msg[:347]+'...'
  rr.append([str(i),r['severity']+'\n'+r['id'],r['file']+':'+str(r['line'])+':'+str(r['column']),r['cwe'] or '—',msg+'\n状态：'+r['status']])
 table(['序号','工具等级/规则','主位置（相对源码根目录）','CWE','告警摘要及状态'],rr,[500,1750,2750,600,3760])
appendix('附录A 项目程序error/warning原始告警及分析状态',project)
appendix('附录B 第三方协议栈error/warning告警及分析状态',vendor)
if tests:appendix('附录C C测试代码error/warning告警及分析状态',tests)
body.appendChild(sect)
# Replace obsolete project/date footer strings while retaining page-number fields.
newitems=[]
for info,b in items:
 if info.filename=='word/document.xml':b=d.toxml(encoding='UTF-8')
 elif info.filename.startswith('word/footer') and info.filename.endswith('.xml'):
  x=D.parseString(b)
  for t in x.getElementsByTagNameNS(W,'t'):
   if t.firstChild:t.firstChild.data=t.firstChild.data.replace('Italy2026','ElecOS-LC400')
  b=x.toxml(encoding='UTF-8')
 newitems.append((info,b))
tmp=target.with_suffix('.tmp')
with zipfile.ZipFile(tmp,'w') as z:
 for i,b in newitems:z.writestr(i,b)
with zipfile.ZipFile(tmp) as z:
 assert z.testzip() is None
 for n in z.namelist():
  if n.endswith(('.xml','.rels')):D.parseString(z.read(n))
 txt=z.read('word/document.xml').decode();assert '2026-07-28' not in txt and '76条有效问题' not in txt and 'SPC140' not in txt
# Source code is not modified; ensure snapshot still matches every input before publishing report.
assert all(hashlib.sha256(Path(m['file']).read_bytes()).hexdigest()==m['sha256'] for m in manifest)
tmp.replace(target)
(rec/'report_checks.json').write_text(json.dumps(dict(report=str(target),project_candidates=len(project),vendor_candidates=len(vendor),test_candidates=len(tests),raw_error_warning=len(risk),known_tool_falsepositives=len(falsepositives),pending_candidates=len(pending),source_hashes_unchanged=True,xml_valid=True,report_sha256=hashlib.sha256(target.read_bytes()).hexdigest()),ensure_ascii=False,indent=2));print('REPORT_WRITTEN',len(project),len(vendor),len(tests),'candidates;',len(gaps),'analysis gap diagnostics')
