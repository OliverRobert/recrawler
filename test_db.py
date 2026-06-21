# test_db.py
from db_manager import DBManager

db = DBManager()

print("1. 正在插入测试数据...")
db.insert_resource("测试图片1", "http://example.com/1.jpg", "static/downloaded/1.jpg", "image")
db.insert_resource("猫咪可爱图", "http://example.com/cat.jpg", "static/downloaded/cat.jpg", "image")

print("\n2. 正常查询数据：")
res = db.query_images()
print(res)

print("\n3. 模糊查询测试（只查‘猫咪’）：")
res_cat = db.query_images(keyword="猫咪")
print(res_cat)
