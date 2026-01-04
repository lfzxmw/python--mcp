"""
异步爬虫实现示例：`async_handle(input)`
- 支持 aiohttp 并发抓取
- 支持超时、重试、User-Agent 与同域限制
- 如果需要 JS 渲染，可用 `fetch_with_playwright` 回退（可选）
"""
from typing import Dict, Any, List, Set
import asyncio
from urllib.parse import urljoin, urlparse
import aiohttp
from bs4 import BeautifulSoup

DEFAULT_HEADERS = {
    "User-Agent": "apify-mcp-async/1.0 (+https://example.com)"
}


def _get_domain(url: str) -> str:
    return urlparse(url).netloc


# Playwright 回退：用于渲染 JS 内容并返回完整 HTML
async def fetch_with_playwright(url: str, timeout: int = 15) -> str:
    try:
        from playwright.async_api import async_playwright
    except Exception as e:
        raise RuntimeError("playwright is not installed or failed to import: {}".format(e))

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.goto(url, wait_until='networkidle', timeout=timeout * 1000)
            html = await page.content()
            return html
        finally:
            await context.close()
            await browser.close()


def _extract_author_and_time(container) -> Dict[str, str]:
    """尝试从一个包含文章信息的 DOM 节点中抽取作者与发布时间（尽量宽松匹配）。"""
    author = ''
    publish_time = ''

    # 作者：寻找 class 含 author/user/name 的元素，或 data-author 等属性
    author_tag = container.find(lambda tag: tag.name in ('a', 'span', 'div') and (tag.get('class') and any('author' in c or 'user' in c or 'name' in c for c in tag.get('class'))))
    if not author_tag:
        author_tag = container.find(attrs={'data-author': True})
    if author_tag:
        author_text = author_tag.get_text(strip=True)
        # 尝试从作者文本中提取纯作者名，去除日期、阅读量和关注数等信息
        # 例如: "程序员鱼皮2025-12-1621,648阅读5分钟关注" -> "程序员鱼皮"
        if author_text:
            # 查找数字开头的日期模式 (YYYY-MM-DD)
            import re
            date_match = re.search(r'\d{4}-\d{1,2}-\d{1,2}', author_text)
            if date_match:
                author = author_text[:date_match.start()].strip()
            else:
                # 如果没有找到日期模式，尝试其他分隔符
                # 例如: "作者名 阅读数" -> "作者名"
                parts = re.split(r'阅读|关注|点赞|收藏|分享', author_text)
                author = parts[0].strip()

    # 时间：time 标签或 class 包含 time/date 的元素
    time_tag = container.find('time') or container.find(lambda tag: tag.get('class') and any('time' in c or 'date' in c for c in tag.get('class')))
    if time_tag and time_tag.get('datetime'):
        publish_time = time_tag.get('datetime')
    elif time_tag:
        publish_time = time_tag.get_text(strip=True)

    return {'author': author, 'publish_time': publish_time}


def parse_juejin_list(html: str, base_url: str) -> List[Dict[str, str]]:
    """从掘金列表页 HTML 中抽取文章项：title, url, excerpt, author, publish_time。

    注意：掘金很多页面通过 JS 加载，如果未能抽取到文章列表，调用者应考虑使用 Playwright 回退渲染页面。
    """
    soup = BeautifulSoup(html, 'html.parser')
    articles: List[Dict[str, str]] = []

    # 常见的文章链接以 /post/ 开头或包含 /post/
    for a in soup.find_all('a', href=True):
        href = a['href']
        if '/post/' in href:
            full = urljoin(base_url, href)
            title = a.get_text(strip=True)
            # 尝试找同级或父级的简介文本
            excerpt = ''
            parent = a.parent
            if parent:
                desc = parent.find('p')
                if desc:
                    excerpt = desc.get_text(strip=True)

            # 试着在父元素或祖先元素中抽取作者/时间信息
            container = parent
            for _ in range(4):
                if container is None:
                    break
                info = _extract_author_and_time(container)
                if info['author'] or info['publish_time']:
                    break
                container = container.parent

            article = {'title': title, 'url': full, 'excerpt': excerpt}
            article.update(info)
            articles.append(article)

    # 去重并返回
    seen = set()
    unique = []
    for it in articles:
        if it['url'] not in seen:
            seen.add(it['url'])
            unique.append(it)
    return unique


def clean_html_content(html: str) -> str:
    """清洗 HTML：去除脚本、样式、广告、导航、侧栏等，提取正文段落与标题并返回干净的纯文本。"""
    soup = BeautifulSoup(html, 'html.parser')
    # 移除不需要的标签
    for tag in soup(['script', 'style', 'noscript', 'header', 'footer', 'nav', 'aside', 'form', 'iframe', 'svg', 'figure']):
        tag.decompose()

    # 移除 class 或 id 包含广告/分享/相关推荐等的节点
    bad_keywords = ['ad', 'ads', 'sponsor', 'sponsored', 'share', 'recommend', 'related', 'cookie', 'comment', 'subscribe', 'toolbar', 'button']

    def is_bad(tag):
        cls = tag.get('class') or []
        tid = tag.get('id') or ''
        for c in cls:
            if any(k in c.lower() for k in bad_keywords):
                return True
        if any(k in tid.lower() for k in bad_keywords):
            return True
        return False

    for tag in soup.find_all(is_bad):
        tag.decompose()

    # 收集有实际文本的段落与标题
    parts = []
    for el in soup.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li']):
        text = el.get_text(separator=' ', strip=True)
        if not text:
            continue
        # 过滤掉过短或明显不是正文的文本
        if len(text) < 5:
            continue
        # 排除常见的分享/阅读按钮文案
        if any(tok in text.lower() for tok in ['分享', '作者', '关注', '阅读', '收藏', '评论', '继续阅读']):
            # 仍可能包含正文中的有用信息（作者/阅读数等），不完全排除，但倾向过滤
            # 当文本过长时仍保留
            if len(text) < 30:
                continue
        parts.append(text)

    cleaned = '\n\n'.join(parts)
    # 规范化空白
    cleaned = '\n'.join([line.strip() for line in cleaned.splitlines() if line.strip()])
    return cleaned


def parse_juejin_article(html: str) -> Dict[str, str]:
    """从文章页 HTML 中抽取正文内容、作者与发布时间的更准确信息。

    返回 dict 包含 'content'（清洗后的纯文本）和可选 'author'/'publish_time'。"""
    soup = BeautifulSoup(html, 'html.parser')

    # 尝试定位文章主要容器以缩小搜索范围
    selectors = [
        'article',
        'div.article',
        'div.article-content',
        'div.post-content',
        'div.content',
        'div.main',
    ]
    content_html = ''
    for sel in selectors:
        node = soup.select_one(sel)
        if node and node.get_text(strip=True):
            content_html = str(node)
            break

    if not content_html:
        node = soup.find(lambda tag: tag.name == 'div' and tag.get('class') and any('content' in c or 'article' in c for c in tag.get('class')))
        if node:
            content_html = str(node)

    target_html = content_html if content_html else str(soup)

    cleaned = clean_html_content(target_html)

    # 尝试提取作者/时间
    info = _extract_author_and_time(soup)
    author = info.get('author', '')
    publish_time = info.get('publish_time', '')

    return {'content': cleaned, 'author': author, 'publish_time': publish_time, 'raw_html': target_html}


async def _fetch(session: aiohttp.ClientSession, url: str, timeout: int = 10) -> str:
    async with session.get(url, timeout=timeout) as resp:
        # aiohttp will decode based on headers; fallback to bytes decode
        text = await resp.text(errors='ignore')
        return text


async def async_handle(input: Dict[str, Any]) -> Dict[str, Any]:
    start_url = input.get('start_url') if isinstance(input, dict) else None
    if not start_url:
        raise ValueError("missing 'start_url' in input")

    max_pages = int(input.get('max_pages', 5))
    concurrency = int(input.get('concurrency', 5))
    headers = {**DEFAULT_HEADERS, **(input.get('headers') or {})}
    timeout = int(input.get('timeout', 10))

    visited: Set[str] = set()
    queue: List[str] = [start_url]
    results: List[Dict[str, Any]] = []
    domain = _get_domain(start_url)

    sem = asyncio.Semaphore(concurrency)

    async with aiohttp.ClientSession(headers=headers) as session:
        async def handle_url(url: str):
            async with sem:
                if url in visited or len(visited) >= max_pages:
                    return
                try:
                    html = await _fetch(session, url, timeout=timeout)
                    soup = BeautifulSoup(html, 'html.parser')
                    # title 提取更健壮
                    title = ''
                    if soup.title and soup.title.string:
                        title = soup.title.string.strip()
                    else:
                        # 尝试 meta og:title
                        og = soup.find('meta', property='og:title')
                        if og and og.get('content'):
                            title = og['content'].strip()

                    # 提取链接（同域）
                    links = []
                    for a in soup.find_all('a', href=True):
                        href = urljoin(url, a['href'])
                        if href.startswith('http') and _get_domain(href) == domain:
                            links.append(href)

                    # 加入队列
                    for l in links:
                        if l not in visited and l not in queue:
                            queue.append(l)

                    entry = {'url': url, 'title': title, 'links_count': len(links)}

                    # site-specific parsing: 掘金（juejin.cn）
                    if input.get('site') == 'juejin':
                        try:
                            articles = parse_juejin_list(html, url)
                            # 如果解析不到文章并且用户允许，回退到 Playwright 渲染
                            if (not articles) and input.get('use_playwright'):
                                try:
                                    rendered = await fetch_with_playwright(url, timeout=input.get('timeout', 15))
                                    articles = parse_juejin_list(rendered, url)
                                except Exception:
                                    # 忽略 Playwright 的错误，保留空列表
                                    articles = []

                            # 如果需要抓取每篇文章的正文内容
                            if articles and input.get('fetch_articles_content'):
                                limit = int(input.get('articles_limit', 5))
                                new_articles = []
                                for art in articles[:limit]:
                                    aurl = art.get('url')
                                    art_content = {}
                                    try:
                                        if input.get('use_playwright'):
                                            # 使用 Playwright 渲染文章页以获取动态内容
                                            rendered = await fetch_with_playwright(aurl, timeout=input.get('timeout', 15))
                                            art_content = parse_juejin_article(rendered)
                                        else:
                                            # 使用 aiohttp 会尝试获取静态 HTML
                                            async with session.get(aurl, timeout=input.get('timeout', 10)) as r:
                                                html = await r.text(errors='ignore')
                                                art_content = parse_juejin_article(html)
                                    except Exception as e:
                                        art_content = {'content': '', 'error': str(e)}
                                    art.update(art_content)
                                    new_articles.append(art)
                                articles = new_articles

                            entry['articles'] = articles
                        except Exception:
                            entry['articles'] = []

                    results.append(entry)
                    visited.add(url)
                except Exception as e:
                    results.append({'url': url, 'error': str(e)})
                    visited.add(url)

        tasks = []
        while queue and len(visited) < max_pages:
            url = queue.pop(0)
            tasks.append(asyncio.create_task(handle_url(url)))
            # 限制任务数，等待部分完成以控制内存
            if len(tasks) >= concurrency:
                await asyncio.gather(*tasks)
                tasks = []

        if tasks:
            await asyncio.gather(*tasks)

    return {'start_url': start_url, 'pages_crawled': len(visited), 'results': results}


# 兼容同步调用的 wrapper
def handle(input: Dict[str, Any]) -> Dict[str, Any]:
    return asyncio.get_event_loop().run_until_complete(async_handle(input))
