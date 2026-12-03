from pathlib import Path
from xml.dom import minidom as D
import zipfile,json,collections,hashlib,subprocess,copy,re
rec=Path('docs/LC4-1文档修订记录/2026-12-03/Cppcheck静态扫描_2.22.0_正式');target=Path('docs/输入材料G2_LC(EM1000)/G2项目代码静态分析报告.docx');W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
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
sev=collections.Counter(r['severity'] for r in risk);falsepositives=[r for r in risk if r['status'].startswith('工具模型误报')];pending=[r for r in risk if r not in falsepositives]
projsev=collections.Counter(r['severity'] for r in project);vsev=collections.Counter(r['severity'] for r in vendor)
add('G2本地控制器代码静态分析报告','31',True,32)
add('产品：ElecOS-LC400    应用版本：V01R01C01',size=21)
add('分析工具：Cppcheck 2.22.0    扫描日期：2026-12-03',size=21)
heading('一、分析概述')
add(f'以交付源码为对象执行C/C++静态风险扫描。纳入{len(manifest)}个独立源文件，其中项目程序141个、第三方协议栈185个、C测试代码2个；第三方相同内容的185个副本按SHA-256去重。对Modbus身份模块分别检查启用TEE及文件密钥的编译配置，统计时合并重复告警。')
add(f'按规则ID、工具等级、主位置文件/行/列和消息去重后，error/warning原始代码告警共{len(risk)}条：error {sev["error"]}条、warning {sev["warning"]}条。项目程序{len(project)}条（error {projsev["error"]}、warning {projsev["warning"]}），第三方协议栈{len(vendor)}条（error {vsev["error"]}、warning {vsev["warning"]}），C测试代码{len(tests)}条。其中识别并验证工具库模型误报{len(falsepositives)}条，剩余待处置风险候选{len(pending)}条。工具等级表示诊断类别，不等同漏洞严重度；静态告警需要结合代码、调用条件及测试判定。')
add('重点风险包括故障屏蔽数组边界与循环上限不一致、BMS心跳变量未初始化、配置解析/数据格式化类型不匹配，以及异常返回路径文件描述符释放不完整。优先处理可能影响内存安全、控制数据和持续运行的项目代码问题；第三方告警按实际编译、链接与功能启用情况逐项确定影响。')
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
 ['基线标识',scope['git_head']+'；扫描源文件SHA-256清单摘要：'+hashlib.sha256((rec/'source_manifest.json').read_bytes()).hexdigest()]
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
heading('三、重点风险分析')
sub('3.1 故障屏蔽数组越界（优先级P1）')
add('位置：logger/base/ip_config_update.c:315–317及相关更新循环。DI_IGNORE与sys_cfg->fault_ignore使用FAULT_IGNORE_NUM=10定义容量，而复制循环使用MAX_DISIG_NUM=300；访问索引可超过数组末端。该问题具有直接代码证据，可能破坏相邻内存并影响故障屏蔽配置与设备稳定性。应统一数组容量与实际业务条目数，在每次访问前约束索引，并覆盖9/10/299等边界及配置更新路径测试。')
sub('3.2 BMS心跳变量未初始化（优先级P1）')
add('位置：logger/bms/bms_xieneng.c:326、421–424。局部INT8U hb声明后未设置初值，在通信分支中先转换并发送，随后才执行hb++。该问题具有直接代码证据，首次心跳值不确定；应按协议设置初值并检查重连和回绕语义，验证冷启动、重连及持续发送场景。')
sub('3.3 输入解析及数据格式化类型不匹配（优先级P1/P2）')
add('代表位置：logger/base/ip_config_update.c的IP解析；lc_data/build_lc_data/lc_data/db_work.c:1044、1051、1240等数据格式化分支。工具报告%d/%hd等与目标指针类型不匹配，以及%f与整数实参不匹配。需结合变量定义逐项修正，核对有符号、位宽、浮点含义和数值范围；解析接口还应检查返回字段数及输入长度。数据入库场景须验证输出值正确，不能仅以编译或日志可输出作为通过依据。')
sub('3.4 RPMsg异常返回路径资源泄漏（优先级P2）')
add('位置：goose/goose_test/rpch_common.c:113、137、166。open成功后write失败的返回路径未先close(fd)，具有直接代码证据。反复失败可能耗尽文件描述符，降低持续运行能力。应集中释放已取得的描述符，并通过写入失败注入和描述符计数验证各分支。是否随正式固件编译、调用该辅助单元，应结合最终构建清单判定。')
sub('3.5 空指针、分配失败及第三方代码线索（优先级P1/P2）')
add('工具对内存分配失败和指针使用顺序给出告警；第三方libiec61850还存在未初始化数据、空指针及内存释放相关候选。应逐条确认分配器失败语义、调用方约束、控制流和实际启用功能，再确定修复、升级上游版本或有证据的不受影响处置。静态扫描输出不直接证明网络可达或可利用，也不应在没有依据时批量标记误报。')
sub('3.6 工具库模型误报说明')
add('logger/base/heart_beat.c:88的nullPointer告警源于Cppcheck 2.22.0的posix.cfg将pthread_cond_init第二参数错误标记为not-null。该调用传入NULL以使用默认属性，AArch64 SDK pthread.h明确允许此用法。独立最小样例在启用posix模型时复现，移除该模型后告警消失。该条保留在原始告警表中并标记为工具模型误报，从待处置风险候选数量中扣除；未修改产品代码或批量抑制其他告警。')
heading('四、扫描覆盖与限制')
add(f'分析器输出诊断记录{len(diagnostics)}条，其中影响配置解析或有效配置提取的诊断{len(gaps)}条；这些记录不计入error/warning代码风险候选。正常检查级别对复杂条件的路径推导有限，输入文件数量不等于全部路径均已验证。')
diagcounts=collections.Counter(r['id'] for r in diagnostics);table(['诊断类型','数量','含义'],[[k,v,{'checkersReport':'分析器检查器启用状态','normalCheckLevelMaxBranches':'normal级别分支路径推导上限','tooManyConfigs':'固定目标配置未覆盖所有预处理组合','toomanyconfigs':'固定目标配置未覆盖所有预处理组合','missingIncludeSystem':'系统头文件未展开，使用库模型','missingInclude':'部分头文件不可解析，需检查包含路径','noValidConfiguration':'该单元未提取到有效分析配置','preprocessorErrorDirective':'预处理配置诊断','syntaxError':'分析器解析诊断'}.get(k,'按分析器原始诊断说明解释')] for k,v in diagcounts.most_common()],[3300,760,5300])
if gaps:
 table(['诊断','文件/位置','说明'],[[r['id'],r['file']+':'+str(r['line']),r['message'][:450]] for r in gaps],[1900,3400,4060])
add('本扫描为源码静态分析，不执行设备控制或升级。未覆盖动态并发、硬件时序、实际证书/网络配置、整机二进制与SBOM漏洞适用性；也不替代编译器告警、单元/集成测试、模糊测试和目标设备验收。对第三方源码及辅助文件的结果须以正式发布构建清单确定产品影响范围。')
heading('五、整改与验收要求')
table(['优先级','工作项','验收依据'],[
 ['P1','数组越界、未初始化控制数据、影响数据正确性的格式错误、可达空指针/缓冲区问题','边界及异常输入测试通过；同基线复扫无对应告警或有可审计的分析结论'],
 ['P2','资源回收、错误处理、日志格式、分配失败路径和协议栈告警适用性分析','失败注入/重复执行稳定；资源占用可回收；第三方受影响结论有编译和调用证据'],
 ['P3','style/performance/portability改进、未使用变量与冗余条件','按代码规范治理并回归；确认清理未改变控制行为'],
 ['覆盖闭环','缺失头文件、解析配置、复杂分支与其他语言检查','补齐配置并对受影响单元重扫；其他语言使用相应分析器建立独立结果']
],[1100,3600,4660])
add('每条风险记录应指定责任人、处置期限、适用范围、代码修改或不受影响理由、测试与复扫结果。未获得修复与验证证据的项目保持未关闭；本报告不将工具返回码0解释为无风险。')
add(f'结论：已完成规定源码与配置的Cppcheck扫描，识别{len(risk)}条error/warning原始告警；扣除{len(falsepositives)}条已验证工具模型误报后，待处置风险候选为{len(pending)}条。优先解决有直接代码证据的数组越界、心跳未初始化和异常路径资源释放问题，并完成类型匹配与第三方适用性分析后复扫。风险闭环以逐项处置和验证记录为准。')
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
