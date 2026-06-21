# 1. 创建名为 web_crawler 的专属虚拟环境，指定 Python 版本为 3.10
conda create -n web_crawler python=3.10 -y

# 2. 激活进入该虚拟环境
conda activate web_crawler

#3
pip install flask flask-cors requests beautifulsoup4 pillow torch torchvision playwright

#4
playwright install chromium

#5
# 启动 Flask 后端服务器
python app.py

#6
在浏览器中访问 http://127.0.0.1:5000