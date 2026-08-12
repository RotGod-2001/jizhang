"""PythonAnywhere WSGI 入口"""
import sys
import os

# 项目路径（PA 用户名见部署文档，替换 jizhang）
path = '/home/你的用户名/jizhang'
if path not in sys.path:
    sys.path.insert(0, path)

from app import app as application
