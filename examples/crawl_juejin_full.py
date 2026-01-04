"""示例：抓取掘金首页并渲染每篇文章内容（Top N）并打印摘要（每篇显示前 300 字）。"""
import asyncio
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import apify_mcp_async as crawler


async def main():
    cfg = {
        'start_url': 'https://juejin.cn',
        'max_pages': 1,
        'concurrency': 3,
        'site': 'juejin',
        'timeout': 30,
        'use_playwright': True,
        'fetch_articles_content': True,
        'articles_limit': 5,
    }
    res = await crawler.async_handle(cfg)

    for art in res['results'][0].get('articles', [])[:5]:
        print('---')
        print('title:', art.get('title'))
        print('url:', art.get('url'))
        content = art.get('content', '') or art.get('excerpt', '')
        print('content-preview:', content[:300].replace('\n', ' '))


if __name__ == '__main__':
    asyncio.run(main())
