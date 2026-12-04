from pathlib import Path
import subprocess,json
base=Path('lc_data/build_lc_data').resolve();out=Path('/tmp/g2-staticfix-lcdata-build');out.mkdir(exist_ok=True)
sources=sorted((base/'lc_data').glob('*.c'))+sorted((base/'lib').glob('*.c'));objects=[]
with Path('/tmp/g2-staticfix-lcdata-build.log').open('w') as log:
 for i,p in enumerate(sources):
  obj=out/(str(i)+'_'+p.stem+'.o');cmd=['aarch64-linux-gnu-gcc','-std=gnu99','-Wall','-pthread','-g','-I'+str(base/'include'),'-I'+str(base/'include/lib'),'-c',str(p),'-o',str(obj)];r=subprocess.run(cmd,stdout=log,stderr=log)
  if r.returncode:raise SystemExit('Compile failed: '+str(p))
  objects.append(str(obj))
 cmd=['aarch64-linux-gnu-gcc',*objects,'-L'+str(base/'lib'),'-pthread','-lzlog','-lm','-lmysqlclient','-lssl','-lcrypto','-lrt','-lstdc++','-o',str(out/'lc_data')];r=subprocess.run(cmd,stdout=log,stderr=log);assert r.returncode==0
print('AArch64 lc_data compile/link passed:',len(sources),'translation units')
