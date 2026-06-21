# clean_all.py
import os
import shutil

def reset_project():
    print("正在启动全栈系统一键重置程序...")

    # 1. 清空下载的媒体文件
    download_dir = os.path.join("static", "downloaded")
    if os.path.exists(download_dir):
        # 删掉整个文件夹再重建，确保彻底清空
        shutil.rmtree(download_dir)
        os.makedirs(download_dir, exist_ok=True)
        print(" -> [成功] 已清空 static/downloaded/ 目录下的所有物理文件。")
    
    # 2. 清空并删除双数据库文件
    db_dir = "database"
    if os.path.exists(db_dir):
        for file in os.listdir(db_dir):
            file_path = os.path.join(db_dir, file)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
            except Exception as e:
                print(f" -> [警告] 删除数据库文件 {file} 失败，可能因为 app.py 还在运行并占用了它。错误: {e}")
        print(" -> [成功] 已彻底抹除主备双数据库文件。")

    print("\n🎉 项目重置完成！现在重新运行 `python app.py` 即可获得一个全新的干净系统。")

if __name__ == "__main__":
    reset_project()