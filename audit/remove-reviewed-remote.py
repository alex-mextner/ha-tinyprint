#!/usr/bin/env python3
"""Strict removal of reviewed physical backup copies; never follow original Git pointers."""
import os,sys,json,stat,tarfile,logging,datetime,atexit
from pathlib import Path
os.umask(0o077)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
ld=Path('/tmp/odroid-backup-cleanup-20261205');ld.mkdir(mode=0o700,exist_ok=True)
if ld.is_symlink() or stat.S_IMODE(ld.stat().st_mode)!=0o700 or ld.stat().st_uid!=os.getuid():raise RuntimeError('Private log directory identity mismatch')
log=ld/('remove-reviewed-'+stamp+'.log');logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.FileHandler(log),logging.StreamHandler()]);logging.info('start log=%s',log);atexit.register(lambda:logging.info('complete log=%s',log));sys.excepthook=lambda t,v,tb:logging.error('failure %s %s',t.__name__,str(v)[:1500])
request=json.loads(sys.stdin.buffer.readline());mode=request['mode'];plan=request['plan'];roots=plan['roots']
if os.uname().nodename!='odroidn2':raise RuntimeError('Host mismatch')
ALLOWED_PARENT=Path('/mnt/wd500/home-offload/xp/ha-tinyprint')
if plan['project']!='ha-tinyprint' or len(roots)!=8:raise RuntimeError('First reviewed batch scope mismatch')
def ss(st):return {'device':st.st_dev,'inode':st.st_ino,'mode':stat.S_IMODE(st.st_mode),'bytes':st.st_size,'mtime_ns':st.st_mtime_ns,'ctime_ns':st.st_ctime_ns,'uid':st.st_uid,'gid':st.st_gid,'nlink':st.st_nlink,'kind':'directory' if stat.S_ISDIR(st.st_mode) else 'file' if stat.S_ISREG(st.st_mode) else 'symlink' if stat.S_ISLNK(st.st_mode) else 'special'}
def chain(p):
 for q in [*reversed(p.parents),p]:
  st=q.lstat()
  if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode):raise RuntimeError('Nonphysical ancestor '+str(q))
 return ss(p.lstat())
def under(t,r):return t.startswith('/') if r=='/' else t==r or t.startswith(r.rstrip('/')+'/')
def guard_owners():
 hits=[];unreadable=set();unreadable_maps=set();seen=0
 for pid in Path('/proc').iterdir():
  if not pid.name.isdigit() or int(pid.name)==os.getpid():continue
  seen+=1
  for q in [pid/'cwd',pid/'root',pid/'exe']:
   try:target=os.readlink(q)
   except FileNotFoundError:continue
   except PermissionError:unreadable.add(pid.name);continue
   if any(under(target,r['path']) for r in roots):hits.append({'pid':int(pid.name),'handle':q.name,'target':target})
  try:
   maps=(pid/'maps').read_text()
  except FileNotFoundError:maps=''
  except PermissionError:unreadable_maps.add(pid.name);maps=''
  for line in maps.splitlines():
   fields=line.split(maxsplit=5)
   if len(fields)!=6:continue
   target=fields[5].removesuffix(' (deleted)').replace('\\040',' ').replace('\\011','\t').replace('\\134','\\')
   if any(under(target,r['path']) for r in roots):hits.append({'pid':int(pid.name),'handle':'maps','target':target,'permissions':fields[1]})
  try:fds=list((pid/'fd').iterdir())
  except FileNotFoundError:continue
  except PermissionError:unreadable.add(pid.name);continue
  for q in fds:
   try:target=os.readlink(q)
   except (FileNotFoundError,PermissionError):continue
   if any(under(target.removesuffix(' (deleted)'),r['path']) for r in roots):hits.append({'pid':int(pid.name),'handle':'fd/'+q.name,'target':target})
 if hits:raise RuntimeError('Live process owns source paths: '+json.dumps(hits))
 return {'observed_processes':seen,'target_owners':hits,'unreadable_process_ids':sorted(unreadable,key=int),'unreadable_maps_process_ids':sorted(unreadable_maps,key=int)}
def mount_guard():
 text=Path('/proc/self/mountinfo').read_text();relevant=[];mounts=[];source_subtrees=[]
 def decode(v):return v.replace('\\040',' ').replace('\\011','\t').replace('\\134','\\')
 for l in text.splitlines():
  parts=l.split();m={'id':parts[0],'device':parts[2],'root':decode(parts[3]),'point':decode(parts[4]),'line':l};mounts.append(m)
  if any(under(m['point'],r['path']) for r in roots):raise RuntimeError('Mount at/below source '+m['point'])
  if m['point'] in ['/','/mnt','/mnt/wd500']:relevant.append(l)
 for r in roots:
  covering=[m for m in mounts if under(r['path'],m['point'])]
  if not covering:raise RuntimeError('No covering mount for source')
  base=max(covering,key=lambda m:len(m['point']))
  device=str(os.major(r['signature']['device']))+':'+str(os.minor(r['signature']['device']))
  if base['device']!=device:raise RuntimeError('Covering mount device mismatch')
  fs_path=str(Path(base['root'])/Path(r['path']).relative_to(base['point']));source_subtrees.append({'path':r['path'],'filesystem_path':fs_path,'device':device,'covering_mount_id':base['id']})
  for m in mounts:
   if m['id']==base['id'] or m['device']!=device:continue
   if under(fs_path,m['root']) or under(m['root'],fs_path):raise RuntimeError('Another mount exposes source filesystem subtree: '+m['point']+' root='+m['root'])
 return {'mountinfo':text,'covering_mount_lines':relevant,'source_filesystem_subtrees':source_subtrees}

def validate(root):
 p=Path(root['path'])
 if p.parent not in [ALLOWED_PARENT/'.worktrees',ALLOWED_PARENT/'.git/worktrees']:raise RuntimeError('Source outside exact reviewed parents')
 now=chain(p)
 for k in ['device','inode','mode','mtime_ns','ctime_ns']:
  if now[k]!=root['signature'][k]:raise RuntimeError('Root signature changed '+str(p)+' '+k)
 if now['device']!=2081:raise RuntimeError('Source device mismatch')
 expected={x['relative']:x for x in root['files']};dirs={x['relative']:x for x in root['directories']};observed_files={};observed_dirs={};todo=[p]
 while todo:
  cur=todo.pop()
  for q in cur.iterdir():
   rel=str(q.relative_to(p));st=q.lstat();v=ss(st)
   if stat.S_ISDIR(st.st_mode):
    if rel not in dirs:raise RuntimeError('Unexpected directory '+str(q))
    for k in ['device','inode','mode','mtime_ns','ctime_ns']:
     if v[k]!=dirs[rel][k]:raise RuntimeError('Directory changed '+str(q)+' '+k)
    observed_dirs[rel]=v;todo.append(q)
   else:
    if rel not in expected or not stat.S_ISREG(st.st_mode):raise RuntimeError('Unexpected or nonregular source '+str(q))
    for k in ['device','inode','mode','bytes','mtime_ns','ctime_ns']:
     if v[k]!=expected[rel][k]:raise RuntimeError('File changed '+str(q)+' '+k)
    observed_files[rel]=v
 if set(observed_files)!=set(expected) or set(observed_dirs)!=set(dirs):raise RuntimeError('Complete directory inventory changed '+str(p))
 return {'path':str(p),'signature':now,'files':len(observed_files),'directories':len(observed_dirs)}
owners=guard_owners();mounts=mount_guard();checks=[validate(r) for r in roots]
if mode=='preflight':
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host':os.uname().nodename,'owners':owners,'mounts':mounts,'roots':checks,'log':str(log)}));sys.exit(0)
if mode not in ['verify','execute']:raise RuntimeError('Unknown operation mode')
# Re-read all source bytes into an uncompressed stream. Ubuntu compares SHA256 to the pushed snapshot.
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|',format=tarfile.PAX_FORMAT) as tf:
 for r in roots:
  p=Path(r['path'])
  for x in r['files']:
   q=p/x['relative']
   with os.fdopen(os.open(q,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
    before=ss(os.fstat(f.fileno()))
    if any(before[k]!=x[k] for k in ['device','inode','mode','bytes','mtime_ns','ctime_ns']):raise RuntimeError('Changed before byte validation')
    m=tarfile.TarInfo(x['verification_key']);m.size=x['bytes'];m.mode=x['mode'];tf.addfile(m,f)
    after=ss(os.fstat(f.fileno()))
    if before!=after:raise RuntimeError('Changed during byte validation')
sys.stdout.buffer.flush();logging.info('source byte stream complete; waiting for Ubuntu verification')
ack=sys.stdin.buffer.readline().decode().strip()
expected_ack=('VERIFIED_DELETE ' if mode=='execute' else 'VERIFIED_ONLY ')+request['plan_sha256']
if ack!=expected_ack:raise RuntimeError('Ubuntu byte verification acknowledgement absent/mismatched')
# Recheck the exact inventories, mounts and live owners immediately before the reviewed mutation.
owners2=guard_owners();mounts2=mount_guard();checks2=[validate(r) for r in roots]
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mode':mode,'plan_sha256':request['plan_sha256'],'archive_repository':plan['archive_repository'],'archive_ref':plan['archive_ref'],'archive_sha':plan['archive_sha'],'owners_before':owners2,'mountinfo_before':mounts2,'roots_before':checks2,'removed':[],'log':str(log)}
state=Path('/home/ultra/.local/state/backup-worktree-cleanup-20261205');state.mkdir(mode=0o700,exist_ok=True);receipt_path=state/('ha-tinyprint-'+mode+'-'+stamp+'.json')
def save():
 tmp=receipt_path.with_suffix('.json.tmp');tmp.write_text(json.dumps(receipt,indent=2)+'\n');os.chmod(tmp,0o600);tmp.replace(receipt_path)
save()
if mode=='execute':
 if not request.get('parent_reviewed'):raise RuntimeError('Parent exact-manifest review not recorded')
 # Exact inode-bound entries only. Unknown additions cause rmdir failure and remain untouched.
 for r in roots:
  p=Path(r['path']);parent_fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);root_fd=os.open(p.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent_fd)
  try:
   st=ss(os.fstat(root_fd))
   if any(st[k]!=r['signature'][k] for k in ['device','inode','mode']):raise RuntimeError('Root changed before removal')
   for x in r['files']:
    parts=Path(x['relative']).parts;fd=os.dup(root_fd)
    try:
     for n in parts[:-1]:
      nxt=os.open(n,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nxt
     st=ss(os.stat(parts[-1],dir_fd=fd,follow_symlinks=False))
     if any(st[k]!=x[k] for k in ['device','inode','mode','bytes','mtime_ns','ctime_ns']):raise RuntimeError('File changed before unlink')
     os.unlink(parts[-1],dir_fd=fd)
    finally:os.close(fd)
   for x in sorted(r['directories'],key=lambda x:len(Path(x['relative']).parts),reverse=True):
    parts=Path(x['relative']).parts;fd=os.dup(root_fd)
    try:
     for n in parts[:-1]:
      nxt=os.open(n,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nxt
     st=ss(os.stat(parts[-1],dir_fd=fd,follow_symlinks=False))
     if any(st[k]!=x[k] for k in ['device','inode','mode']):raise RuntimeError('Directory changed before rmdir')
     os.rmdir(parts[-1],dir_fd=fd)
    finally:os.close(fd)
   os.close(root_fd);root_fd=None;os.rmdir(p.name,dir_fd=parent_fd)
  finally:
   if root_fd is not None:os.close(root_fd)
   os.close(parent_fd)
  if p.exists() or p.is_symlink():raise RuntimeError('Source still exists after removal')
  receipt['removed'].append({'path':str(p),'source_inode':r['signature']['inode'],'files':len(r['files']),'directories':len(r['directories']),'completed_at':datetime.datetime.now(datetime.timezone.utc).isoformat()});save();logging.info('removed exact preserved copy path=%s files=%d',p,len(r['files']))
receipt['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();save();logging.info('receipt=%s removed_roots=%d',receipt_path,len(receipt['removed']))
