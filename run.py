import sys
import os
sys.stdout.reconfigure(encoding='utf-8')

from waitress import serve
from app import app, get_geo_json

if __name__ == '__main__':
    print('=== 批后监管 Web 系统（生产模式） ===')
    data = get_geo_json()
    meta = data.get('metadata', {})
    print(f'项目总数: {meta.get("total", 0)}')
    print(f'有空间位置: {meta.get("with_geometry", 0)}')
    print(f'仅表格数据: {meta.get("without_geometry", 0)}')
    print()
    print('服务地址: http://0.0.0.0:5000')
    print('本机访问: http://localhost:5000')
    print('按 Ctrl+C 停止服务')
    print('=' * 40)
    serve(app, host='0.0.0.0', port=5000)
