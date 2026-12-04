from pathlib import Path
import subprocess,hashlib,json,os,time,concurrent.futures,datetime
root=Path('/home/wx/WorkStation/ItemCode/62443-4-2');os.chdir(root)
rec=root/'docs/LC4-1文档修订记录/2026-12-03/Cppcheck问题修复/复扫结果';rec.mkdir(parents=True,exist_ok=True)
bin=Path('/tmp/g2-cppcheck/cppcheck-2.22.0/cppcheck');cfg=Path('/tmp/g2-cppcheck/cppcheck-2.22.0/cfg')
exts={'.c','.cpp','.cc','.cxx'}
def sources(path):
 return sorted(p for p in Path(path).rglob('*') if p.is_file() and p.suffix in exts and not any(x in {'CMakeFiles','build','.deps','tests','mysqlib'} or x.startswith('build-') for x in p.parts))
def incs(paths):
 return sorted(set(str(p.parent) for path in paths for p in Path(path).rglob('*.h') if not any(x=='CMakeFiles' or x=='build' or x.startswith('build-') for x in p.parts)))
loggerincs=[str(p) for p in Path('logger').iterdir() if p.is_dir() and p.name not in {'.deps','tests','build','build-deploy'}]+['logger/mysqlib/include','logger/.deps/openssl-arm64/include','logger/.deps/optee-arm64/include','optee_ta_examples/ta/crypto_ta/include']
lcincs=['lc_data/build_lc_data/include','lc_data/build_lc_data/include/lib','lc_data/build_lc_data/lc_data/include','lc_data/build_lc_data/lc_data/include/lib','logger/.deps/openssl-arm64/include']
ginc=incs(['goose/libiec61850/src','goose/libiec61850/hal','goose/libiec61850/config'])+['goose/goose_test','goose/goose_test/security','logger/.deps/openssl-arm64/include']
tinc=['logger/.deps/optee-arm64/include','optee_ta_examples/ta/crypto_ta/include','optee_ta_examples','optee_ta_examples/dev_kit/include','optee_ta_examples/dev_kit/include/generated']
groups={
 'logger':(sources('logger'),loggerincs,['MODBUS_WITH_TEE=1']),
 'lc_data':(sources('lc_data/build_lc_data/lc_data')+sources('lc_data/build_lc_data/lib'),lcincs,[]),
 'goose_app':(list(Path('goose/goose_test').glob('*.c'))+list(Path('goose/goose_test/security').glob('*.c')),ginc,[]),
 'tee_host':([Path('exec/app/tee/crypto_ta_client.c')]+list(Path('optee_ta_examples/host').glob('*.c')),tinc[:3],[]),
 'tee_ta':(list(Path('optee_ta_examples/ta/crypto_ta').glob('*.c')),tinc,[]),
 'tools':(list(Path('tools/optee_persistence').glob('*.c'))+list(Path('provisioning').glob('*.c'))+list(Path('tools/modbus_gui').glob('*.c')),tinc[:3]+loggerincs,['LC_PYTHON_SITE="runtime/lib/python3/site-packages"']),
 'thirdparty_iec61850':(sources('goose/libiec61850/src')+sources('goose/libiec61850/hal')+sources('goose/goose_test/src')+sources('goose/goose_test/hal'),ginc+incs(['goose/goose_test/src','goose/goose_test/hal']),[]),
 'tests':(list(Path('logger/tests').glob('*.c'))+list(Path('goose/goose_test/tests').glob('*.c')),loggerincs+ginc+tinc[:3],[])
}
# Path-based source roots above omit generated build trees. Deduplicate source bytes only
# within vendor copies; every first-party compilation unit retains its own path.
seen={};aliases={};man=[]
for group,(files,includes,defines) in groups.items():
 unique=[]
 for f in sorted(set(files)):
  h=hashlib.sha256(f.read_bytes()).hexdigest()
  if group=='thirdparty_iec61850' and any(x in {'win32','bsd','macos'} for x in f.parts):continue
  if group=='thirdparty_iec61850' and h in seen:aliases[str(f)]=seen[h];continue
  if group=='thirdparty_iec61850':seen[h]=str(f)
  unique.append(f);man.append(dict(file=str(f),group=group,sha256=h,bytes=f.stat().st_size))
 groups[group]=(unique,includes,defines)
(rec/'source_manifest.json').write_text(json.dumps(man,ensure_ascii=False,indent=2));(rec/'deduplicated_vendor_aliases.json').write_text(json.dumps(aliases,ensure_ascii=False,indent=2))
commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
(rec/'scan_scope.json').write_text(json.dumps(dict(date='2026-12-03',tool='Cppcheck 2.22.0',git_head=commit,counts={g:len(v[0]) for g,v in groups.items()},vendor_aliases=len(aliases),excluded=['build/CMakeFiles/generated outputs','origin historical copies','deploy/build-output and provisioning/build-output copies','OP-TEE dev_kit implementation and SDK source (headers used only)','third-party upstream examples/tools/tests and non-Linux HAL variants','virtual environments and binary-only dependencies','Python/JavaScript/shell/SQL; outside Cppcheck C/C++ language coverage']),ensure_ascii=False,indent=2))
env=dict(os.environ,LD_LIBRARY_PATH='/tmp/g2-cppcheck/root/usr/lib/x86_64-linux-gnu')
def run(group,values):
 files,includes,defines=values
 if not files:return
 folder=rec/group;folder.mkdir(exist_ok=True);(folder/'final-build-cache').mkdir(exist_ok=True)
 fl=folder/'files.txt';fl.write_text('\n'.join(map(str,files))+'\n');incl=folder/'includes.txt';incl.write_text('\n'.join(includes)+'\n')
 cmd=[str(bin),'--enable=warning,style,performance,portability,information','--std=c99','--platform=unix64','--max-configs=1','--xml','--xml-version=2','--quiet','-j2','--file-list='+str(fl),'--includes-file='+str(incl),'--cppcheck-build-dir='+str(folder/'final-build-cache'),'--library='+str(cfg/'std.cfg'),'--library='+str(cfg/'posix.cfg'),'-D__linux__=1','-D__aarch64__=1','-D__LP64__=1','-D__unix__=1','-U_WIN32','-U_WIN64','-U__MINGW32__','-U__CYGWIN__','-U_MSC_VER','-U__APPLE__','-U__IAR_SYSTEMS_ICC__']+['-D'+x for x in defines]
 
 if group=='thirdparty_iec61850':cmd+=['--include=/usr/aarch64-linux-gnu/include/linux/version.h']
 if group=='tee_ta':cmd+=['-UTEE_CORE_API_REQUIRED_MAJOR_VERSION','-UTEE_CORE_API_REQUIRED_MINOR_VERSION','-UTEE_CORE_API_REQUIRED_MAINTENANCE_VERSION','-U__TEE_API_COMPAT_H','-U__OPTEE_CORE_API_COMPAT_1_1']
 (folder/'command.json').write_text(json.dumps(cmd,indent=2));start=time.time()
 with (folder/'stdout.log').open('w') as out,(folder/'raw.xml').open('w') as err:r=subprocess.run(cmd,stdout=out,stderr=err,env=env)
 result=dict(group=group,source_files=len(files),returncode=r.returncode,elapsed_seconds=round(time.time()-start,2));(folder/'execution.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True);return result
print('SCAN_COUNTS',json.dumps({g:len(v[0]) for g,v in groups.items()}), 'vendor_duplicates',len(aliases),flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 results=list(pool.map(lambda kv:run(*kv),groups.items()))
(rec/'executions.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
