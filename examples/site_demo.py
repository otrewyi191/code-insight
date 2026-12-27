"""Build *only* a new synthetic, offline repository used by the regression tests."""
import argparse
from datetime import datetime, timezone, timedelta
import os
from pathlib import Path
import subprocess
import textwrap

ASPECT = '''\
package demo;
@Aspect
@Component
public class AuditAspect {
    private final AuditSink audit;
    public AuditAspect(AuditSink audit) { this.audit = audit; }

    @Around("@annotation(Audited)")
    public Object trace(ProceedingJoinPoint joinPoint) throws Throwable {
        try {
            Object value = joinPoint.proceed();
            audit.record("success", taskId());
            return value;
        } catch (Throwable failure) {
            audit.record("failed", taskId());
            throw failure;
        }
    }
}
'''
JOB = '''\
package demo;
@Component
public class SiteJob {
    private SftpClient sftp;
    private HistoryRepository repository;
    private SiteConfig site;
    private Logger log;

    @Audited
    @Scheduled(cron = "0 30 2 * * *", zone = "${site.timezone}")
    public void syncDaily() {
        if (!site.enabled()) return;
        Path file = Files.createTempFile(site.downloadDir(), "incoming", ".csv");
        try {
            sftp.connect(site.host(), site.port(), credentials.getPassword());
            sftp.download(site.remotePath(), file);
            String payload = Files.readString(file);
            repository.save(parse(payload));
            log.debug("imported", taskId());
        } catch (IOException ex) {
            log.debug("sync.failed", ex);
            throw new ImportFailure("sync.failed", ex);
        }
    }

    @Async
    public void background() {
        sftp.download(site.remotePath(), site.downloadDir());
        log.debug("download completed");
    }
}
'''
PYAPP = '''\
from fastapi import FastAPI, HTTPException
app = FastAPI()

@app.post("/imports")
def submit(count: int):
    if count <= 0:
        raise HTTPException(status_code=422)
    return submit_to_queue(count)

def retail(count):
    if count <= 0:
        raise ValueError("count")
    amount = count * 3
    if count >= 20:
        amount -= 2
    return amount

def wholesale(count):
    if count <= 0:
        raise ValueError("count")
    amount = count * 3
    if count >= 20:
        amount -= 2
    return amount
'''
def build(root,now=None):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CEILING_DIRECTORIES=str(root.parent),GIT_ALLOW_PROTOCOL="")
    now = now or datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    def git(*args):
        return subprocess.run(["git","-c","core.autocrlf=false","-c","core.hooksPath="+os.devnull,*args],
                cwd=root,env=env,check=True,capture_output=True).stdout.decode().strip()
    def put(name,value):
        p=root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(textwrap.dedent(value).lstrip().encode("utf8"))
    def commit(index,label,tag=None):
        env['GIT_AUTHOR_DATE']=env['GIT_COMMITTER_DATE']=(now-timedelta(days=14-index)).isoformat()
        git("add","--all")
        git("commit","-qm",label)
        if tag: git("tag",tag)
    git("init","-q")
    git("config","user.name","Synthetic Reviewer")
    git("config","user.email","fixture@example.invalid")
    put("service/App.java",'''\
        package demo;
        @SpringBootApplication
        @EnableAspectJAutoProxy
        @EnableScheduling
        @EnableAsync
        public class App {}
    ''')
    put("service/Audited.java","package demo;\n@Retention(RetentionPolicy.RUNTIME)\npublic @interface Audited {}\n")
    put("service/AuditAspect.java",ASPECT)
    put("service/application.properties","logging.level.root=INFO\nsite.enabled=true\n")
    put("db/V1__history.sql","CREATE TABLE history (id BIGINT PRIMARY KEY, amount INT NOT NULL);\n")
    put("api/orders.py",PYAPP)
    put("api/receipt.py","def price(count):\n    return count*3\n")
    put("compose.yaml","services:\n  service:\n    build: ./service\n  api:\n    build: ./api\n")
    commit(0,"bootstrap","v1.0")
    for i in range(1,5):
        rate=i+3
        put("api/orders.py",PYAPP.replace("count * 3","count * %d"%rate)+"\n".join(
            "\ndef tier%d(count):\n    return count >= %d\n"%(j,j*10) for j in range(1,i+1)))
        put("api/receipt.py","def price(count):\n    return count*%d\n"%rate)
        commit(i, "feat ORD-%s add tier and adjust fees"%(100+i))
    git("branch","-M","main")
    git("checkout","-qb","feature/site")
    put("service/SiteJob.java",JOB)
    put("service/application.properties",'''\
        logging.level.root=INFO
        site.enabled=true
        site.timezone=Europe/Berlin
        site.host=2001:db8::1
        site.port=22
        site.downloadDir=/var/tmp/incoming
        site.password=${SFTP_PASSWORD}
        site.protocol=sftp
    ''')
    put("db/V2__site.sql","ALTER TABLE history ADD COLUMN site_id BIGINT NOT NULL;\nCREATE UNIQUE INDEX site_record ON history(site_id, id);\n")
    put("service/messages_en.properties","sync.failed=Site {0} failed at {1}\n")
    put("service/messages_zh.properties","sync.failed=站点 {0} 同步失败\n")
    commit(6,"feat OPS-42 site import","site-sync")
    put("service/SiteJob.java",JOB.replace('    @Scheduled','    // Schedule the site import\n    @Scheduled').replace('if (!site','if  (!site'))
    commit(7,"style source only","format-only")
    put("service/SiteJob.java",(root/'service/SiteJob.java').read_text('utf8').replace('    @Audited\n',''))
    commit(8,"remove method annotation","audit-removed")
    put("service/SiteJob.java",JOB)
    commit(9,"restore binding","audit-restored")
    git("checkout","-q","-b","review-case","site-sync")
    return root

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_path",type=Path)
    p.add_argument('--as-of',help='YYYY-MM-DD in UTC, use 2026-12-27 for bundled samples')
    args=p.parse_args()
    build(args.new_path,datetime.fromisoformat(args.as_of).replace(tzinfo=timezone.utc) if args.as_of else None)
    print("Created v1.0 / main / site-sync (HEAD) / format-only / audit-removed / audit-restored")

