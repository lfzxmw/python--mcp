"""示例：抓取掘金首页并把前 N 篇文章的完整清洗后正文与元数据保存为 JSON 文件。"""
import asyncio
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import apify_mcp_async as crawler

OUTPUT_DIR = Path(__file__).resolve().parents[1] / 'outputs'
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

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

    # 抽取文章列表并保存为 JSON
    articles = []
    results = res.get('results') or []
    if results:
        for art in results[0].get('articles', []):
            item = {
                'title': art.get('title'),
                'url': art.get('url'),
                'author': art.get('author'),
                'publish_time': art.get('publish_time'),
                'content': art.get('content') or art.get('excerpt') or '',
            }
            articles.append(item)

    out_path = OUTPUT_DIR / 'juejin_articles.json'
    with out_path.open('w', encoding='utf-8') as f:
        json.dump({'source': 'juejin', 'start_url': cfg['start_url'], 'articles': articles}, f, ensure_ascii=False, indent=2)

    print(f'Saved {len(articles)} articles to {out_path}')

if __name__ == '__main__':
    asyncio.run(main())
