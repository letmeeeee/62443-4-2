from pathlib import Path
import xml.etree.ElementTree as E,json,csv,collections,hashlib,subprocess
rec=Path('docs/LC4-1文档修订记录/2026-12-03/Cppcheck问题修复/复扫结果')
parser_ids={'syntaxError','internalAstError','internalError','preprocessorErrorDirective','unknownMacro','cppcheckError','missingInclude','missingIncludeSystem','noValidConfiguration','purgedConfiguration','toomanyconfigs','tooManyConfigs','normalCheckLevelMaxBranches','checkersReport','checkLevelNormal','unmatchedSuppression'}
rows={};rawcounts={};executions=[]
for f in sorted(rec.glob('*/raw.xml')):
 group=f.parent.name;es=E.parse(f).findall('.//error');rawcounts[group]=dict(collections.Counter(e.get('severity') for e in es))
 ex=f.parent/'execution.json'
 if ex.exists():executions.append(json.loads(ex.read_text()))
 for e in es:
  loc=[dict(l.attrib) for l in e.findall('location')];primary=loc[0] if loc else {};file=primary.get('file',e.get('file0',''));line=int(primary.get('line','0'));col=int(primary.get('column','0'));id=e.get('id');sev=e.get('severity')
  diagnostic=id in parser_ids or sev=='information'
  key=(id,sev,file,line,col,e.get('msg'))
  if key in rows:rows[key]['profiles'].append(group);continue
  item=dict(id=id,severity=sev,file=file,line=line,column=col,cwe=e.get('cwe',''),message=e.get('msg'),verbose=e.get('verbose'),locations=loc,profiles=[group],diagnostic=diagnostic,inconclusive=e.get('inconclusive','false'))
  item['scope']='thirdparty' if group=='thirdparty_iec61850' else ('test' if group=='tests' else 'project')
  item['status']='待分析'
  if diagnostic:item['status']='分析诊断（非代码缺陷）'
  elif file in ['logger/base/ip_config_update.c'] and id in ['arrayIndexOutOfBounds','arrayIndexOutOfBoundsCond']:
   item['status']='代码证据确认：数组10项，循环上限300'
  elif file=='logger/bms/bms_xieneng.c' and id=='uninitvar':item['status']='代码证据确认：hb声明后先读后递增'
  elif file=='goose/goose_test/rpch_common.c' and id=='resourceLeak':item['status']='代码证据确认：write失败返回前未close'
  elif file=='logger/base/heart_beat.c' and id=='nullPointer' and line==88:item['status']='工具模型误报：pthread_cond_init第二参数允许NULL，posix.cfg错误标记not-null'
  elif file=='goose/goose_test/src/mms/asn1/ber_encoder.c' and id=='ctunullpointer':item['status']='工具路径误报：encodeUserData(NULL,...,false,...)仅计算长度，实际编码分支不执行；真实函数Sanitizer边界测试通过'
  elif id.startswith('invalidPrintfArgType') or id.startswith('invalidScanfArgType'):item['status']='类型不匹配告警，需按声明逐项整改验证'
  rows[key]=item
out=list(rows.values());out.sort(key=lambda r:(r['scope'],r['file'],r['line'],r['id'],r['column']))
for i,r in enumerate(out,1):r['record']='CP-%04d'%i
(rec/'normalized_findings.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
with (rec/'normalized_findings.csv').open('w',newline='') as f:
 fields=['record','scope','severity','id','file','line','column','cwe','status','message','inconclusive'];w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(out)
risks=[r for r in out if not r['diagnostic'] and r['severity'] in ('error','warning')]
summary={'raw_by_profile':rawcounts,'deduplicated_all':dict(collections.Counter(r['severity'] for r in out)), 'diagnostics':dict(collections.Counter(r['id'] for r in out if r['diagnostic'])),'code_findings':{scope:dict(collections.Counter(r['severity'] for r in out if r['scope']==scope and not r['diagnostic'])) for scope in ['project','thirdparty','test']},'error_warning_by_id':dict(collections.Counter(r['id'] for r in risks)), 'module_error_warning':dict(collections.Counter(r['profiles'][0] for r in risks)), 'risk_candidates':len(risks), 'known_tool_falsepositives':sum(r['status'].startswith('工具') for r in risks), 'pending_candidates':sum(not r['status'].startswith('工具') for r in risks), 'executions':executions, 'cppcheck_tag':'2.22.0','cppcheck_source_commit':subprocess.check_output(['git','-C','/tmp/g2-cppcheck/cppcheck-2.22.0','rev-parse','HEAD'],text=True).strip(),'cppcheck_binary_sha256':hashlib.sha256(Path('/tmp/g2-cppcheck/cppcheck-2.22.0/cppcheck').read_bytes()).hexdigest()}
(rec/'scan_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(json.dumps(summary,ensure_ascii=False,indent=2))
