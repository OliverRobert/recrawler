import os
import threading

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

from db_manager import DBManager
import crawler

app = Flask(__name__)
CORS(app)

db = DBManager()
crawl_lock = threading.Lock()
crawl_stop_event = threading.Event()


@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/static/downloaded/<path:filename>')
def serve_download(filename):
    return send_from_directory(os.path.join('static', 'downloaded'), filename)


@app.route('/api/crawl', methods=['POST'])
def trigger_crawl():
    data = request.get_json(silent=True) or {}
    target_url = (data.get('url') or '').strip()
    options = data.get('options') or {}

    if not target_url:
        return jsonify({"success": False, "message": "参数错误，请输入合法的 URL"}), 400

    if crawler.crawl_progress.get("status") == "crawling":
        return jsonify({"success": False, "message": "当前已有任务正在进行中，请稍后再试"}), 400

    target_label = (options.get('target_label') or '').strip()
    image_filter = options.get('image_filter') or {}

    if image_filter.get('enabled') and not target_label:
        return jsonify({"success": False, "message": "请先输入目标类别，例如 cat / dog / tiger"}), 400

    options['target_label'] = target_label

    with crawl_lock:
        crawl_stop_event.clear()
        thread = threading.Thread(
            target=crawler.start_crawl_task,
            args=(target_url, db, options, crawl_stop_event),
            daemon=True,
        )
        thread.start()

    return jsonify({"success": True, "message": "多媒体爬虫已在后台成功启动！"})


@app.route('/api/crawl/stop', methods=['POST'])
def stop_crawl():
    if crawler.crawl_progress.get("status") != "crawling":
        return jsonify({"success": False, "message": "当前没有正在运行的任务"}), 400

    crawl_stop_event.set()
    crawler.crawl_progress["message"] = "正在终止任务..."
    return jsonify({"success": True, "message": "已发送终止信号"})


@app.route('/api/progress', methods=['GET'])
def get_progress():
    return jsonify(crawler.crawl_progress)


@app.route('/api/images', methods=['GET'])
def get_images():
    keyword = request.args.get('keyword', '')
    raw_images = db.query_images(keyword=keyword)

    valid_images = []
    for img in raw_images:
        local_file_path = img['local_path'].replace('/', os.sep)
        if os.path.exists(local_file_path):
            valid_images.append(img)
        else:
            print(f"⚠️ [系统自愈检测] 发现幽灵资源！文件 {img['local_path']} 已不存，正在自动清理双数据库记录...")
            db.delete_image(img['id'])

    return jsonify({"success": True, "data": valid_images})


@app.route('/api/image/<int:img_id>', methods=['PUT'])
def rename_image(img_id):
    data = request.get_json(silent=True) or {}
    new_title = (data.get('title') or '').strip()
    if not new_title:
        return jsonify({"success": False, "message": "缺少必要的新名称"}), 400
    db.update_image_title(img_id, new_title)
    return jsonify({"success": True, "message": "重命名成功！"})


@app.route('/api/image/<int:img_id>', methods=['DELETE'])
def delete_image(img_id):
    local_path = db.delete_image(img_id)
    if local_path and os.path.exists(local_path):
        try:
            os.remove(local_path)
        except Exception as e:
            print(f"Failed to delete file from disk: {e}")
    return jsonify({"success": True, "message": "多媒体资源已彻底删除！"})


if __name__ == '__main__':
    print("正在启动多媒体高可用网络爬虫服务...")
    app.run(host='0.0.0.0', port=5000, debug=True)
