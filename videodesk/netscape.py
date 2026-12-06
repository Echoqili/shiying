"""Unified Netscape cookies.txt import/export for site-scoped encrypted sessions."""
from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

from .browser_login import save_session, site_cookies
from .core import data_root

SITES = ('youtube', 'douyin')
NETSCAPE_HEADER = '# Netscape HTTP Cookie File\n# https://curl.se/rfc/cookie_spec.html\n'

# Netscape files carry no User-Agent. Importing cookies from a browser while
# sending yt-dlp's default UA can trigger site checks, so let the user pick the
# browser the file came from. The "auto" option keeps yt-dlp's own default.
USER_AGENTS = {
    'auto': '',
    'chrome': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
               '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'),
    'edge': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
             '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0'),
    'firefox': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) '
                'Gecko/20100101 Firefox/133.0'),
    'custom': None,
}


def resolve_user_agent(choice: str, custom: str = '') -> str:
    """Map a browser choice to a UA string; 'custom' uses the user's text."""
    if choice == 'custom':
        return custom.strip()
    return USER_AGENTS.get(choice, '')


def session_label(site: str) -> str:
    return {'youtube': 'YouTube', 'douyin': '抖音'}.get(site, site)


def marker_names(site: str) -> tuple[str, ...]:
    return (('SAPISID', '__Secure-3PAPISID', 'LOGIN_INFO') if site == 'youtube'
            else ('sessionid', 'sessionid_ss', 'sid_guard'))


def export_path(site: str) -> Path:
    if site not in SITES:
        raise ValueError('不支持的登录站点')
    return data_root() / (site + '-cookies.txt')


def parse_netscape(text: str) -> list[dict]:
    """Parse Netscape cookies.txt, keeping `#HttpOnly_` prefixes and expirations."""
    cookies = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        http_only = line.startswith('#HttpOnly_')
        if line.startswith('#') and not http_only:
            continue
        if http_only:
            line = line[len('#HttpOnly_'):]
        fields = line.split('\t')
        if len(fields) < 7:
            continue
        domain, include_sub, path, secure, expiry, name, value = fields[:7]
        domain = domain.strip().lstrip('.')
        if not domain or not name.strip():
            continue
        try:
            expires = int(float(expiry.strip()))
        except ValueError:
            expires = -1
        if expires > 0 and expires <= time.time():
            continue
        cookies.append({
            'domain': ('.' if include_sub.strip().upper() == 'TRUE' else '') + domain,
            'name': name.strip(), 'value': value.strip(), 'path': path.strip() or '/',
            'expires': expires if expires > 0 else -1,
            'secure': secure.strip().upper() == 'TRUE', 'httpOnly': http_only,
        })
    return cookies


def format_netscape(cookies: list[dict]) -> str:
    lines = [NETSCAPE_HEADER.rstrip('\n'), '']
    for item in cookies:
        domain = item.get('domain', '')
        lines.append('\t'.join((
            ('#HttpOnly_' if item.get('httpOnly') else '') + domain,
            'TRUE' if domain.startswith('.') else 'FALSE',
            item.get('path') or '/',
            'TRUE' if item.get('secure') else 'FALSE',
            str(int(item['expires'])) if item.get('expires', -1) > 0 else '0',
            item.get('name', ''), item.get('value', ''),
        )))
    return '\n'.join(lines) + '\n'


def export_netscape(site: str, emit=None) -> Path:
    """Export an encrypted session to a Netscape file for use in other tools."""
    from .browser_login import load_session
    session = load_session(site)
    cookies = session.get('cookies') or []
    if not cookies:
        raise ValueError(f'还没有 {session_label(site)} 的登录会话，请先登录或导入 Cookies。')
    path = export_path(site)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        temporary.write_text(format_netscape(cookies), encoding='utf-8', newline='\n')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    detail = (f'{session_label(site)} Cookies 已导出到：{path}（明文文件，请自行保管；'
              '会话本身仍以加密形式保存，到期后可删除此文件）')
    if emit:
        emit('done', detail=detail, path=str(path))
    return path


def import_netscape(path: Path, site: str, emit=None, user_agent: str = '') -> bool:
    """Import a Netscape file, keep only the target site, and encrypt the session."""
    path = Path(path)
    if not path.is_file():
        raise ValueError('所选的 Cookies 文件不存在。')
    try:
        text = path.read_text(encoding='utf-8-sig', errors='replace')
    except OSError:
        raise ValueError('无法读取 Cookies 文件，请确认编码与权限。') from None
    cookies = site_cookies(parse_netscape(text), site)
    if not cookies:
        raise ValueError(f'文件中没有 {session_label(site)} 的 Cookies，请导出该站点的完整会话后重试。')
    signed_in = save_session(cookies, user_agent, site)
    exported = export_netscape(site)
    detail = (f'{session_label(site)} Cookies 已导入并加密保存。'
              + ('已检测到登录标记。' if signed_in else '未检测到登录标记，如下载失败请重新导出完整会话。')
              + f' 同时导出到：{exported}（明文文件，请自行保管）')
    if emit:
        emit('done', detail=detail, path=str(exported))
    return signed_in


def session_status(site: str) -> str:
    """Short status line for the settings page; never exposes cookie values."""
    from .browser_login import load_session
    try:
        session = load_session(site)
    except (OSError, ValueError, TypeError, RuntimeError):
        return f'{session_label(site)}：会话无法读取，请重新登录'
    if not session.get('cookies'):
        return f'{session_label(site)}：尚未登录'
    count = len(site_cookies(session['cookies'], site))
    if not count:
        return f'{session_label(site)}：会话已过期，请重新登录'
    return f'{session_label(site)}：已保存 {count} 条 Cookie'


def clear_session(site: str) -> None:
    """Remove both encrypted session and exported plaintext file for one site."""
    if site not in SITES:
        raise ValueError('不支持的登录站点')
    from .browser_login import session_path
    session_path(site).unlink(missing_ok=True)
    export_path(site).unlink(missing_ok=True)
