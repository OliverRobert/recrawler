# test_crawler.py
import time
from db_manager import DBManager
from crawler import start_crawl_task, crawl_progress

# 初始化数据库
db = DBManager()

# 我们选一个图片较多且没有强反爬的公开网页进行测试，比如百度新闻或国内高校官网
# 这里以一个示例网址为例（你可以换成任意你想测试的公开网页）
test_url = "https://www.chinanews.com.cn/photo/"

print(f"开始测试爬取网页: {test_url}")
print("提示：正在检查 robots.txt 并下载...")

# 运行爬虫
start_crawl_task(test_url, db)

# 打印最终爬取状态
print("\n爬取任务结束，最终状态：")
print(crawl_progress)

# 查看数据库里是不是真的存进去了
print("\n查看当前数据库中所有的图片总数：")
all_images = db.query_images()
print(f"当前数据库内共有 {len(all_images)} 条图片记录。")