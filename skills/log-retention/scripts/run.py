"""code-insight offline launcher. Standard library only."""
import sys
from pathlib import Path
sys.dont_write_bytecode=True
if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8',errors='replace')
BASE=Path(__file__).resolve().parent
CORE=BASE/'skills'/'_reverse_core'
if not CORE.is_dir():
    if BASE.name!='scripts':
        names=[p for p in (BASE/'skills').iterdir() if (p/'scripts'/'_reverse_core'/'driver.py').is_file()]
        if len(names)!=1:raise SystemExit('工具包不完整。')
        CORE=names[0]/'scripts'/'_reverse_core'
    else:CORE=BASE/'_reverse_core'
    if not CORE.is_dir():CORE=BASE.parents[1]/'_reverse_core'
sys.path.insert(0,str(CORE))
from driver import main
if __name__=='__main__':
    try:
        local={'code-health':'quality','log-retention':'logs','dfx-review':'dfx','refactor-advisor':'advise','hotspot-analysis':'hotspots'}
        main(local.get(BASE.parent.name) if BASE.name=='scripts' else None)
    except (ValueError,KeyError,OSError,TypeError) as ex:
        if isinstance(ex,ValueError) and type(ex) is ValueError and len(str(ex))<250:
            print(str(ex),file=sys.stderr)
        else:print('请检查运行目录、输入与数据格式。错误类型 '+type(ex).__name__,file=sys.stderr)
        sys.exit(2)
