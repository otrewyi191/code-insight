"""Create a disposable Git project with repeated feature changes. No network or application execution."""
import argparse, os, subprocess, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
HEALTH=Path(os.environ.get('SKILLS_DIR') or ROOT/'skills')/'code-health'/'scripts'/'health.py'

def fixture(root):
    # Isolate this synthetic repository from the user's Git config, worktree and hooks.
    env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_AUTHOR_NAME='Fixture',GIT_COMMITTER_NAME='Fixture',
               GIT_AUTHOR_EMAIL='demo@example.invalid',GIT_COMMITTER_EMAIL='demo@example.invalid')
    def git(*args):
        subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','core.autocrlf=false','-C',str(root),*args],
                       env=env,check=True,capture_output=True)
    def write(path,body):
        f=root/path
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text(body,encoding='utf8')
    def save(daysago,subject):
        when=(datetime.now(timezone.utc)-timedelta(days=daysago)).strftime('%Y-%m-%dT10:00:00+0000')
        env.update(GIT_AUTHOR_DATE=when,GIT_COMMITTER_DATE=when)
        git('add','--all')
        git('commit','-qm',subject)
    git('init','-q')
    write('orders/OrderService.java','''package orders;
import pricing.PriceService;
public class OrderService {
    public int charge(int subtotal) { return PriceService.apply(subtotal); }
    public static int threshold() { return 100; }
}
''')
    write('pricing/PriceService.java','''package pricing;
import orders.OrderService;
public class PriceService {
    public static int apply(int subtotal) {
        return subtotal >= OrderService.threshold() ? subtotal - 10 : subtotal;
    }
}
''')
    def rules(rate):
        for name in ('checkout','renewal'):
            write('billing/'+name+'.py',f'''def process_data(price_cents, member: bool, expedited: bool):
    if price_cents < 0:
        raise ValueError("price")
    discount = price_cents * {rate} // 100 if member else 0
    subtotal = price_cents - discount
    shipping = 800 if expedited else 0
    total = subtotal + shipping
    return max(0, total)
''')
    rules(1)
    save(10,'bootstrap')
    for i in range(1,5):
        rules(i+1)
        write('offers/offer'+str(i)+'.py','DISCOUNT_PERCENT = '+str(i+1)+'\n')
        save(10-i,'feat: promotion '+str(i))
    write('billing/audit.py','def count(items):\n    return len(items)\n')
    save(3,'feat: count requests')
    write('billing/audit.py','def count(items):\n    return len(items or [])\n')
    save(2,'fix: handle missing collection')

def run(output):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        fixture(root)
        subprocess.run([sys.executable,'-I','-B',str(HEALTH),'--root',str(root),'--out',str(output)],check=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    run(p.parse_args().out)
