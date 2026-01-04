"""示例：使用 `src.apify_mcp_async.async_handle` 抓取掘金（juejin.cn）文章列表并打印结果。"""
import asyncio
import json
import sys
from pathlib import Path
# Ensure project root is on PYTHONPATH so 'src' can be imported when running this script directly
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import apify_mcp_async as crawler


async def main():
    cfg = {
        'start_url': 'https://juejin.cn',
        'max_pages': 2,
        'concurrency': 3,
        'site': 'juejin',  # 启用掘金解析器
        'timeout': 10,
    }
    res = await crawler.async_handle(cfg)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
