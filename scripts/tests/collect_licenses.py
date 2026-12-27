"""Collect package metadata and locally available notices for a desktop audit."""
from pathlib import Path
import argparse, json, re, shutil
import xml.etree.ElementTree as ET


def collect(repo: Path, out: Path):
    app = repo / 'client/FufuLauncher'
    assets = json.loads((app / 'obj/project.assets.json').read_text(encoding='utf-8-sig'))
    caches = [Path(path) for path in assets['packageFolders']]
    direct = {x.casefold() for xnode in ET.parse(app / 'FufuLauncher.csproj').iter('PackageReference')
              if (x := xnode.get('Include'))}
    libraries = {name: v['path'] for name, v in assets['libraries'].items() if v['type'] == 'package'}
    extra = {}
    for framework in assets['project']['frameworks'].values():
        for dep in framework.get('downloadDependencies', []):
            name, version = dep['name'], dep['version'].lstrip('[').split(',')[0]
            if name.endswith('win-x64') or 'SDK.NET.Ref' in name:
                key = f'{name}/{version}'
                if key not in libraries:
                    extra[key] = key.lower()
    assert libraries and direct
    out.mkdir(parents=True, exist_ok=False)
    notices = out / 'notices'
    notices.mkdir()
    records = []
    for key, sub in sorted({**libraries, **extra}.items(), key=lambda kv:kv[0].lower()):
        name, version = key.split('/', 1)
        folder = next((base/sub for base in caches if (base/sub).is_dir()), None)
        if folder is None:
            raise FileNotFoundError('Restore the package before collecting notices: ' + key)
        spec = next(folder.glob('*.nuspec'))
        info = ET.parse(spec).find('{*}metadata')
        def value(tag):
            return ' '.join((info.findtext('{*}' + tag) or '').split())
        lic = info.find('{*}license')
        kind = lic.get('type') if lic is not None else 'url'
        declaration = value('license') or value('licenseUrl') or 'UNDECLARED'
        if not declaration.startswith(('http:', 'https:')) and kind == 'url':
            kind = 'unresolved'
        copies = []
        for p in folder.rglob('*'):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(folder)
            if len(rel.parts)>1 and rel.parts[0].lower() in {'build','buildtransitive','tools','runtimes','ref','lib','analyzers','sdk'}:
                if kind != 'file' or rel.as_posix().casefold() != declaration.casefold():
                    continue
            if (kind == 'file' and rel.as_posix().casefold() == declaration.casefold()
                    or re.match(r'^(?:licen[cs]e|notice|third.party.notices?|thirdpartynotices?|ofl|copying|copyright|sdk_license|authors|contributors)(?:[.-].*)?$',p.name,re.I)
                    or (rel.parts[0] == 'ExternalDependencyLicenses' and p.suffix.lower()=='.txt')):
                if p.suffix.lower() not in {'.txt','.md','.rtf','.html',''}:
                    continue
                dest = notices / f'{name}-{version}' / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dest)
                copies.append(dest.relative_to(out).as_posix())
        if kind=='file' and not copies:
            raise ValueError('License file not found: ' + key)
        scope = 'SDK/runtime' if key in extra else 'direct' if name.casefold() in direct else 'transitive/implicit'
        records.append(dict(package=name, version=version, scope=scope, declaration=declaration, type=kind,
                            authors=value('authors'), copyright=value('copyright'), files=sorted(copies)))
    (out/'packages.json').write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def fmt(x):
        return str(x).replace('|','&#124;').replace('<','&lt;').replace('>','&gt;')
    md=['# NuGet 与 SDK 许可证清单','',
        '本清单来自桌面项目实际还原结果和对应版本的本地包，不包含仅测试项目使用的包。列表包含间接依赖、构建工具和部分运行时组件，不能等同于随包二进制清单。所有已收集的原文按包名及版本保存在 notices 中。仅有表达式或 URL 的条目仍需人工核查并补齐公告。','','|组件|版本|来源|许可声明|作者|本地原文数|','|---|---|---|---|---|---:|']
    for r in records:
        entry=r['declaration']
        if entry.startswith(('https://','http://')):entry='[声明]('+entry+')'
        md.append('|'+ '|'.join(fmt(x) for x in [r['package'],r['version'],r['scope'],entry,r['authors'],len(r['files'])])+'|')
    (out/'THIRD_PARTY_NOTICES.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    shutil.copyfile(repo/'client/LICENSE',out/'LICENSE')
    for p in (app/'Licenses').glob('*.txt'):
        shutil.copyfile(p, out/p.name)
    print(f'packages={len(libraries)} direct={sum(r["scope"]=="direct" for r in records)} sdk={len(extra)} '
          f'notices={sum(len(r["files"]) for r in records)} unresolved={sum(r["type"]=="unresolved" for r in records)}')
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    collect(Path(__file__).resolve().parents[2],args.destination.resolve())
