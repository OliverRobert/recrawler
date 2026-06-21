import os
import sqlite3

class DBManager:
    def __init__(self):
        self.db_primary = os.path.join("database", "db_primary.sqlite")
        self.db_backup = os.path.join("database", "db_backup.sqlite")
        os.makedirs("database", exist_ok=True)
        self.init_db(self.db_primary)
        self.init_db(self.db_backup)

    def get_connection(self, db_path):
        conn = sqlite3.connect(db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self, db_path):
        """初始化创建多媒体资源信息表，包含关键的 resource_type 字段"""
        conn = self.get_connection(db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                local_path TEXT NOT NULL,
                resource_type TEXT NOT NULL DEFAULT 'image'
            )
        ''')
        conn.commit()
        conn.close()

    def insert_resource(self, title, url, local_path, resource_type):
        """数据双写机制：同时向主库和备份数据库写入抓取到的多媒体资源"""
        for db, name in [(self.db_primary, "Primary"), (self.db_backup, "Backup")]:
            try:
                conn = self.get_connection(db)
                conn.cursor().execute(
                    "INSERT INTO images (title, url, local_path, resource_type) VALUES (?, ?, ?, ?)",
                    (title, url, local_path, resource_type)
                )
                conn.commit()
                conn.close()
                print(f"Successfully inserted {resource_type} into {name} DB.")
            except Exception as e:
                print(f"Warning: Failed to write to {name} DB ({e})")

    def query_images(self, keyword=""):
        """自动故障切换（Failover）查询：主库异常时自动切换至备库读取数据"""
        sql = "SELECT * FROM images WHERE title LIKE ? ORDER BY id DESC"
        params = (f"%{keyword}%",)
        try:
            conn = self.get_connection(self.db_primary)
            rows = conn.cursor().execute(sql, params).fetchall()
            conn.close()
            print("--- Data fetched from PRIMARY DB ---")
            return [dict(row) for row in rows]
        except Exception as e:
            print(f"!!! PRIMARY DB FAULT DETECTED: {e} !!!")
            print("--- Automatically switching to BACKUP DB ---")
            try:
                conn = self.get_connection(self.db_backup)
                rows = conn.cursor().execute(sql, params).fetchall()
                conn.close()
                return [dict(row) for row in rows]
            except Exception as e_back:
                print(f"Fatal Error: Both databases are down! {e_back}")
                return []

    def update_image_title(self, img_id, new_title):
        """同步更新两个库中的资源名称"""
        for db in [self.db_primary, self.db_backup]:
            try:
                conn = self.get_connection(db)
                conn.cursor().execute("UPDATE images SET title = ? WHERE id = ?", (new_title, img_id))
                conn.commit()
                conn.close()
            except Exception as e:
                print(f"Update failed for {db}: {e}")

    def delete_image(self, img_id):
        """同步从两个数据库中删除多媒体记录，并返回文件的本地物理路径"""
        local_path = None
        for db in [self.db_primary, self.db_backup]:
            try:
                conn = self.get_connection(db)
                row = conn.cursor().execute("SELECT local_path FROM images WHERE id = ?", (img_id,)).fetchone()
                if row:
                    local_path = row['local_path']
                conn.cursor().execute("DELETE FROM images WHERE id = ?", (img_id,))
                conn.commit()
                conn.close()
            except Exception as e:
                print(f"Delete failed for {db}: {e}")
        return local_path