#!/usr/bin/env python3
"""Ubuntu orchestrator: live Git proof, remote byte readback, exact reviewed removal."""
import os,sys,json,hashlib,subprocess,shlex,tarfile,threading,datetime,logging,atexit,re
from pathlib import Path
os.umask(0o077);S=Path('/home/ultra/.local/state/conloca-worktree-cleanup-20261204/odroid');L=Path('/tmp/odroid-backup-cleanup-20261205');L.mkdir(mode=0o700,exist_ok=True)
log=L/('remove-reviewed-local-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.log');logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.FileHandler(log),logging.StreamHandler()]);logging.info('start log=%s',log);atexit.register(lambda:logging.info('complete log=%s',log));sys.excepthook=lambda t,v,tb:logging.error('failure %s %s',t.__name__,str(v)[:1500])
mode='verify' if len(sys.argv)==1 else sys.argv[1]
if mode not in ['verify','execute']:raise RuntimeError('Expected verify or execute')
planfile=S/'delete-plan-ha-tinyprint.json';plan=json.loads(planfile.read_text());plan_sha=hashlib.sha256(planfile.read_bytes()).hexdigest();script=(S/'remove-reviewed-remote.py').read_text();script_sha=hashlib.sha256(script.encode()).hexdigest()
reviewed=False
if mode=='execute':
 if not (S/'transfer-receipts.json').is_file():raise RuntimeError('All-source transfer has not finished; source deletion would interfere')
 approval=json.loads((S/'parent-reviewed-ha-tinyprint.json').read_text())
 if approval.get('plan_sha256')!=plan_sha or approval.get('remote_script_sha256')!=script_sha or approval.get('approved') is not True:raise RuntimeError('Exact parent review mismatch')
 reviewed=True
def run(a):
 p=subprocess.run(a,capture_output=True,timeout=90)
 if p.returncode:raise RuntimeError('Verification command failed exit '+str(p.returncode))
 return p.stdout
repo=plan['archive_repository'];refs=plan['required_refs']
def archive_guard():
 info=json.loads(run(['gh','api','repos/'+repo]));actions=json.loads(run(['gh','api','repos/'+repo+'/actions/permissions']))
 if not info['private'] or info['owner']['id']!=111590326 or actions['enabled']:raise RuntimeError('Archive owner/privacy/Actions protection changed')
 observed={l.split()[1]:l.split()[0] for l in run(['git','ls-remote','https://github.com/'+repo+'.git',*refs]).decode().splitlines()}
 if any(observed.get(k)!=v for k,v in refs.items()):raise RuntimeError('Live archive required ref mismatch')
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'private':True,'owner_id':111590326,'actions_enabled':False,'required_ref_count':len(refs),'all_required_refs_exact':True}
archive_before_stream=archive_guard()
expected={f['verification_key']:f for r in plan['roots'] for f in r['files']};request={'mode':mode,'plan':plan,'plan_sha256':plan_sha,'parent_reviewed':reviewed};receipt_remote=[]
proc=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','odroidn2','python3 -c '+shlex.quote(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
def report():
 for b in proc.stderr:
  line=b.decode(errors='replace').rstrip();logging.info('odroid %s',line)
  m=re.search(r'receipt=(/home/ultra/\.local/state/backup-worktree-cleanup-20261205/ha-tinyprint-[a-z]+-[0-9TZ]+\.json)',line)
  if m:receipt_remote.append(m.group(1))
t=threading.Thread(target=report);t.start();proc.stdin.write((json.dumps(request)+'\n').encode());proc.stdin.flush();seen=set();verified=[]
try:
 with tarfile.open(fileobj=proc.stdout,mode='r|') as tf:
  for m in tf:
   if not m.isfile() or m.name not in expected or m.name in seen:raise RuntimeError('Unexpected or duplicate validation file')
   seen.add(m.name);f=expected[m.name]
   if m.size!=f['bytes'] or m.mode!=f['mode']:raise RuntimeError('Source header changed')
   h=hashlib.sha256();count=0
   with tf.extractfile(m) as source:
    while b:=source.read(1024*1024):h.update(b);count+=len(b)
   if count!=f['bytes'] or h.hexdigest()!=f['sha256']:raise RuntimeError('Source bytes differ from live archived snapshot')
   verified.append({'key':m.name,'sha256':h.hexdigest(),'bytes':count})
 if seen!=set(expected):raise RuntimeError('Source verification incomplete')
 local={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mode':mode,'plan_sha256':plan_sha,'remote_script_sha256':script_sha,'live_refs_verified':refs,'archive_private':True,'actions_enabled':False,'verified_files':verified,'verified_bytes':sum(x['bytes'] for x in verified),'parent_reviewed':reviewed}
 local['archive_before_stream']=archive_before_stream
 local['archive_immediately_before_ack']=archive_guard()
 # The acknowledgement is sent only after every readback byte matches the freshly verified published recovery map.
 proc.stdin.write((('VERIFIED_DELETE ' if mode=='execute' else 'VERIFIED_ONLY ')+plan_sha+'\n').encode());proc.stdin.flush();proc.stdin.close();rc=proc.wait(timeout=120);t.join();logging.info('remote exit=%d byte_verified_files=%d',rc,len(verified))
 if rc:raise RuntimeError('Remote final guard/removal failed; inspect receipt for partial result')
 if len(receipt_remote)!=1:raise RuntimeError('Remote receipt path missing')
 raw=run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','odroidn2','cat '+shlex.quote(receipt_remote[0])]);remote=json.loads(raw)
 if remote['plan_sha256']!=plan_sha or remote['mode']!=mode:raise RuntimeError('Remote receipt mismatch')
 local['remote_receipt']=remote;local['remote_receipt_path']=receipt_remote[0];out=S/('verified-removal-ha-tinyprint-'+mode+'.json');out.write_text(json.dumps(local,indent=2)+'\n');logging.info('complete receipt=%s removed=%d',out,len(remote['removed']))
except BaseException:
 try:proc.stdin.close()
 except Exception:pass
 try:proc.wait(timeout=10)
 except subprocess.TimeoutExpired:proc.terminate()
 t.join(timeout=10)
 raise
