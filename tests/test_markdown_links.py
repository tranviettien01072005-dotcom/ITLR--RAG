"""Local Markdown file links must resolve; historical measurements stay untouched."""
import re
import subprocess
from urllib.parse import unquote


def test_tracked_markdown_file_links_resolve(repo_root):
    # Include new docs before commit; tracked-only checks miss the active working tree.
    paths=set(subprocess.check_output(
        ['git','ls-files','-c','-o','--exclude-standard','-z','--','*.md'],
        cwd=repo_root,text=True).split('\0'))
    broken=[]
    for name in paths:
        if not name or name.startswith('.claude/'):
            continue  # Local agent scratch is not project documentation.
        path=repo_root/name
        if not path.exists():
            continue  # user may remove a tracked doc; git ls-files can lag the worktree
        for link in re.findall(r'(?<!!)\[[^\]]*\]\(([^)]+)\)',path.read_text()):
            target=unquote(link.split('#')[0].strip('<>'))
            if not target or '://' in target or target.startswith(('mailto:','/')):
                continue
            if not (path.parent/target).exists():
                broken.append(f'{name}: {target}')
    assert not broken, '\n'.join(broken)
