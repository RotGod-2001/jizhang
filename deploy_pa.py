"""PythonAnywhere 一键部署脚本（在 PA Bash Console 运行）
用法: python deploy_pa.py 你的用户名
"""
import sys, os, subprocess, shutil

USER = sys.argv[1] if len(sys.argv) > 1 else '你的用户名'
PROJECT = f'/home/{USER}/jizhang'

def run(cmd, shell=True):
    print('>>>', cmd)
    subprocess.run(cmd, shell=shell)

print(f'== 部署到 {PROJECT} ==')
run(f'mkdir -p {PROJECT}')
# 上传代码后执行:
# 1. 虚拟环境
run(f'python -m virtualenv {PROJECT}/venv')
run(f'{PROJECT}/venv/bin/pip install -r {PROJECT}/requirements.txt --quiet')
# 2. 初始化数据库（自动建表）
run(f'cd {PROJECT} && venv/bin/python -c "from app import app, get_db; db=get_db(); db.execute(\'CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, amount REAL NOT NULL, category TEXT, description TEXT, date TEXT NOT NULL, user_id INTEGER, book_id INTEGER, source TEXT, image_path TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, person TEXT)\'); db.execute(\'CREATE TABLE IF NOT EXISTS books (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, icon TEXT)\'); db.execute(\'CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, avatar TEXT)\'); db.execute(\'CREATE TABLE IF NOT EXISTS categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, icon TEXT, color TEXT, type TEXT)\'); db.commit(); print(\\'数据库初始化完成\\')"')
print('''
接下来在 PythonAnywhere Web 标签页:
1. Add a new web app → Manual configuration → Python 3.11
2. Virtualenv: {PROJECT}/venv
3. WSGI 配置文件中把内容替换为:
   import sys
   sys.path.insert(0, '{PROJECT}')
   from app import app as application
4. Static files: /static → {PROJECT}/static
5. 保存 → 访问 用户名.pythonanywhere.com
'''.format(PROJECT=PROJECT))
